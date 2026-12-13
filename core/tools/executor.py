"""core/tools/executor.py — Tool execution with risk tiers and confirmation.

Authorizes and executes validated LLM plans against the tool registry,
governed by the fixed risk table. Safe tools run directly; confirm-tier
tools (and plans with more than MAX_SAFE_STEPS steps) require user
confirmation via voice or HUD buttons; blocked tools are refused.

Confirmation is **asynchronous**: the executor sets a pending confirmation
on the state machine, speaks the question, and returns ``"awaiting"``.
The listening loop then captures a voice yes/no answer in LISTENING state
and resolves the confirmation. This avoids blocking the listening loop's
thread (which would freeze the app).

The executor runs on the listening loop's background thread. It never
touches the HUD directly — it only publishes events to the shared queue
and calls feedback.speak(), both of which are thread-safe.

Usage
-----
    decision = executor.authorize(plan.steps)   # "proceed" | "refuse" | "awaiting"
    if decision == "proceed":
        results = executor.execute_steps(plan.steps)
        speak(plan.speech)
    elif decision == "awaiting":
        # Confirmation pending; the listening loop will capture yes/no
        # and call resolve_and_proceed() when answered.
        pass
    else:
        speak(decision)                         # refusal message
"""

import logging
import queue

import config
from core.state_machine import ConfirmEvent, ConfirmClearedEvent
from core.tools.apps import is_app_running
from core.tools.confirm import ConfirmationWait, match_answer
from core.tools.registry import Registry
from core.tools.risk import get_tier

log = logging.getLogger(__name__)


class Executor:
    """Authorizes and executes validated plans with risk-tier gating.

    Parameters
    ----------
    registry:
        The tool registry (provides handlers and schemas).
    feedback:
        Optional :class:`core.feedback.Feedback` for speaking questions
        and results. speak() is thread-safe and non-blocking.
    publish:
        Optional callable accepting a queue event (ConfirmEvent /
        ConfirmClearedEvent / MessageEvent) for the HUD.
    answer_queue:
        The HUD's outgoing answer queue (yields "yes" / "no" /
        "cancelled" from button clicks).
    state_machine:
        The state machine, used to set/resolve pending confirmations.
    """

    REFUSE_BLOCKED = "I can't do that. That action is not allowed."
    REFUSE_CANCELLED = "Cancelled. I won't do that."
    AWAITING = "awaiting"  # Confirmation pending; wait for voice/button answer.

    def __init__(
        self,
        registry: Registry,
        feedback=None,
        publish=None,
        answer_queue=None,
        state_machine=None,
    ) -> None:
        self._registry = registry
        self._feedback = feedback
        self._publish = publish
        self._answer_queue = answer_queue
        self._sm = state_machine

    # ------------------------------------------------------------------
    # Authorization: risk tier + confirmation
    # ------------------------------------------------------------------

    def authorize(self, steps: list[dict]) -> str:
        """Return "proceed", "refuse", or "awaiting".

        For confirm-tier plans, sets a pending confirmation on the state
        machine, speaks the question, and returns ``"awaiting"``. The
        listening loop captures a voice answer and calls
        :meth:`resolve_and_proceed` when answered.
        """
        if not steps:
            # No action needed — just speak the LLM's reply.
            return "proceed"

        tier = self._max_risk_tier(steps)

        if len(steps) > config.MAX_SAFE_STEPS:
            tier = "confirm"
            log.info(
                "Plan has %d steps (> %d); forcing confirmation.",
                len(steps),
                config.MAX_SAFE_STEPS,
            )

        if tier == "blocked":
            return self.REFUSE_BLOCKED

        if tier == "confirm":
            # Pre-check: if a confirm-tier tool targets an app that isn't
            # running, refuse immediately instead of asking for confirmation.
            for step in steps:
                tool_name = step.get("tool", "")
                arguments = step.get("arguments", {})
                if tool_name == "close_app":
                    app_name = arguments.get("name", "")
                    if app_name and not is_app_running(app_name):
                        return f"{app_name} is not running."
            question = self._build_question(steps)
            self._ask_confirmation(question)
            return self.AWAITING

        return "proceed"

    def _max_risk_tier(self, steps: list[dict]) -> str:
        """Return the highest risk tier among all plan steps.

        Order: blocked > confirm > safe. Unknown tools count as blocked.
        """
        order = {"blocked": 3, "confirm": 2, "safe": 1}
        best = "safe"
        for step in steps:
            tool_name = step.get("tool", "")
            tier = get_tier(tool_name)
            if order.get(tier, 0) > order.get(best, 0):
                best = tier
        return best

    def _build_question(self, steps: list[dict]) -> str:
        """Build a spoken confirmation question from the plan steps."""
        tool_names = [step.get("tool", "").replace("_", " ") for step in steps]
        if len(tool_names) == 1:
            return f"Are you sure you want to {tool_names[0]}?"
        joined = ", ".join(tool_names[:-1]) + f" and {tool_names[-1]}"
        return f"Are you sure you want to {joined}?"

    def _ask_confirmation(self, question: str) -> None:
        """Ask the user for confirmation — non-blocking.

        Publishes ConfirmEvent (HUD panel), speaks the question, and sets
        a pending confirmation on the state machine with a timeout. The
        listening loop captures a voice yes/no answer and resolves it via
        :meth:`resolve_and_proceed`. HUD buttons can also resolve via
        the answer queue (handled by the listening loop).
        """
        # Discard button answers left over from an earlier confirmation so a
        # stale click can never answer this question.
        self._drain_answers()

        if self._publish is not None:
            try:
                self._publish(
                    ConfirmEvent(
                        question=question,
                        timeout=config.CONFIRM_DEFAULT_TIMEOUT,
                    )
                )
            except Exception:  # pragma: no cover - never crash
                log.warning("Failed to publish ConfirmEvent", exc_info=True)

        if self._feedback is not None:
            try:
                self._feedback.speak(question)
            except Exception:  # pragma: no cover - never crash
                log.warning("Failed to speak confirmation question", exc_info=True)

        if self._sm is not None:
            try:
                self._sm.set_confirmation(question, config.CONFIRM_DEFAULT_TIMEOUT)
            except Exception:  # pragma: no cover - never crash
                log.warning("Failed to set pending confirmation", exc_info=True)

    def _drain_answers(self) -> None:
        """Discard queued HUD button answers from a previous confirmation."""
        if self._answer_queue is None:
            return
        while True:
            try:
                self._answer_queue.get_nowait()
            except queue.Empty:
                return
            except Exception:  # pragma: no cover - defensive
                return

    # ------------------------------------------------------------------
    # Resolution: called by the listening loop after voice/button answer
    # ------------------------------------------------------------------

    def resolve_and_proceed(self, answer: str, steps: list[dict], speech_line: str) -> str | None:
        """Resolve a pending confirmation and either proceed or refuse.

        Called by the listening loop after it captures a voice yes/no
        answer (or after HUD button click / timeout).

        Parameters
        ----------
        answer:
            ``"yes"`` or ``"no"``.
        steps:
            The plan steps to execute if answered yes.
        speech_line:
            The LLM's speech line to return if answered yes.

        Returns
        -------
        str | None:
            The speech line to speak if yes, or a refusal message if no.
            ``None`` if no confirmation was pending.
        """
        if self._sm is None or not self._sm.resolve_confirmation(answer):
            return None

        # Publish ConfirmClearedEvent to hide the HUD panel.
        if self._publish is not None:
            try:
                self._publish(ConfirmClearedEvent())
            except Exception:  # pragma: no cover - never crash
                pass

        if answer == "yes":
            log.info("Confirmation answered yes; executing %d step(s).", len(steps))
            results = self.execute_steps(steps)
            # Return the actual tool results so failures are spoken,
            # not the LLM's pre-written confirmation question.
            if results:
                joined = "; ".join(
                    str(r) for r in results if r is not None and str(r).strip()
                )
                if joined:
                    return joined
            if isinstance(speech_line, str) and speech_line.strip():
                return speech_line
            return None
        else:
            log.info("Confirmation answered no; refusing.")
            return self.REFUSE_CANCELLED

    def cancel_confirmation(self) -> None:
        """Clear any pending confirmation and hide the HUD panel.

        Safe to call from any thread; never raises.
        """
        if self._sm is not None:
            try:
                self._sm.clear_confirmation()
            except Exception:  # pragma: no cover - never crash
                log.warning("Failed to clear pending confirmation", exc_info=True)
        if self._publish is not None:
            try:
                self._publish(ConfirmClearedEvent())
            except Exception:  # pragma: no cover - never crash
                pass

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------

    def execute_steps(self, steps: list[dict]) -> list[str]:
        """Execute all validated plan steps in order.

        Returns a list of raw handler result strings (one per step).
        Stops on the first step that returns an error/refusal.
        Never raises.
        """
        results = []
        for step in steps:
            result = self._execute_step(step)
            results.append(result)
            if result.startswith("Error") or result.startswith("Refused"):
                break
        return results

    def _execute_step(self, step: dict) -> str:
        """Execute a single validated plan step."""
        tool_name = step.get("tool", "")
        arguments = step.get("arguments", {})

        tool = self._registry.get(tool_name)
        if tool is None:
            return f"Refused: unknown tool {tool_name}."

        tier = get_tier(tool_name)
        if tier == "blocked":
            return f"Refused: {tool_name} is not allowed."

        try:
            result = tool.handler(arguments)
            log.info("Tool %s executed: %s", tool_name, result)
            if result is None:
                return ""
            return str(result)
        except Exception as exc:  # pragma: no cover - defensive
            # Keep the technical detail in the log; speak a short line.
            log.exception("Tool %s raised: %s", tool_name, exc)
            spoken_name = tool_name.replace("_", " ")
            return f"Error: {spoken_name} failed. Check the log for details."
