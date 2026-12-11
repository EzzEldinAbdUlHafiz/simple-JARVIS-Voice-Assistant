"""core/tools/executor.py — Tool execution with risk tiers and confirmation.

Authorizes and executes validated LLM plans against the tool registry,
governed by the fixed risk table. Safe tools run directly; confirm-tier
tools (and plans with more than MAX_SAFE_STEPS steps) require user
confirmation via voice or HUD buttons; blocked tools are refused.

The executor runs on the listening loop's background thread. It never
touches the HUD directly — it only publishes events to the shared queue
and calls feedback.speak(), both of which are thread-safe.

Usage
-----
    decision = executor.authorize(plan.steps)   # "proceed" | "refuse"
    if decision == "proceed":
        results = executor.execute_steps(plan.steps)
        speak(plan.speech)                      # LLM's own speech line
    else:
        speak(decision)                         # refusal message
"""

import logging

import config
from core.state_machine import ConfirmEvent, ConfirmClearedEvent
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
    voice_matcher:
        Optional callable(text) -> "yes" | "no" | None for matching
        spoken confirmation answers. Supplied by the listening loop when
        it captures a voice response during confirmation.
    """

    REFUSE_BLOCKED = "I can't do that. That action is not allowed."
    REFUSE_CANCELLED = "Cancelled. I won't do that."

    def __init__(
        self,
        registry: Registry,
        feedback=None,
        publish=None,
        answer_queue=None,
        voice_matcher=None,
    ) -> None:
        self._registry = registry
        self._feedback = feedback
        self._publish = publish
        self._answer_queue = answer_queue
        self._voice_matcher = voice_matcher

    # ------------------------------------------------------------------
    # Authorization: risk tier + confirmation
    # ------------------------------------------------------------------

    def authorize(self, steps: list[dict]) -> str:
        """Return "proceed" if the plan may run, or a refusal message.

        Checks the highest risk tier across all steps. Forces confirmation
        for plans with more than MAX_SAFE_STEPS steps. For confirm tier,
        runs the full confirmation flow (panel + spoken question + wait
        for voice/button/timeout).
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
            question = self._build_question(steps)
            if not self._ask_confirmation(question):
                return self.REFUSE_CANCELLED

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

    def _ask_confirmation(self, question: str) -> bool:
        """Ask the user for confirmation; return True if they say yes.

        Publishes ConfirmEvent (HUD panel), speaks the question, then waits
        for the first answer from voice or buttons. Timeout counts as no.
        Always clears the confirmation panel when done.
        """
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

        if self._answer_queue is not None:
            waiter = ConfirmationWait(
                answer_queue=self._answer_queue,
                match_answer=self._voice_matcher,
                timeout=config.CONFIRM_DEFAULT_TIMEOUT,
            )
            answer = waiter.wait()
        else:
            answer = "timeout"

        if self._publish is not None:
            try:
                self._publish(ConfirmClearedEvent())
            except Exception:  # pragma: no cover - never crash
                pass

        return answer == "yes"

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
            return str(result)
        except Exception as exc:  # pragma: no cover - defensive
            log.exception("Tool %s raised: %s", tool_name, exc)
            return f"Error: {tool_name} failed ({exc})."
