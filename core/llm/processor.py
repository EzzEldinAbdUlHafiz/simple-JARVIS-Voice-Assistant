"""LLM processor: interprets recognised text, validates the plan, and
returns the line to speak.

Wires the LLM layer into the listening pipeline: when a SPEECH result
comes in, the text is sent to the LLM provider, the resulting plan is
validated against the tool registry, and the plan's ``speech`` string is
returned for speaking. On any failure, a distinct spoken message is
returned instead.
"""

import logging

import config
from core.llm.base import Plan
from core.llm.exceptions import InvalidResponseError, LLMError
from core.llm.validation import validate_plan
from core.tools.registry import Registry

log = logging.getLogger(__name__)


class LLMProcessor:
    """Interprets recognised text through the LLM and returns what to speak.

    Parameters
    ----------
    provider:
        An :class:`LLMProvider` (Gemini or NIM).
    registry:
        The tool registry used to validate plans.
    logger:
        Optional :class:`core.logger.Logger` for command-cycle logging.
    publish:
        Optional callable accepting a :class:`core.listener.MessageEvent`
        to publish HUD status messages on failure.
    """

    def __init__(
        self,
        provider,
        registry: Registry,
        logger=None,
        publish=None,
    ) -> None:
        self._provider = provider
        self._registry = registry
        self._logger = logger
        self._publish = publish
        # The last successfully validated plan, exposed so the executor
        # (Step 8) can check risk tiers and run confirmation before
        # executing the steps.
        self.last_plan: Plan | None = None

    def set_provider(self, provider) -> None:
        """Replace the LLM provider at runtime (settings change).

        The provider must expose the same ``interpret(text) -> Plan``
        interface as the original (Gemini or NIM).
        """
        self._provider = provider

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def process(self, text: str) -> str | None:
        """Interpret ``text`` via the LLM and return the line to speak.

        Returns the plan's ``speech`` string on success, or a distinct
        spoken error message on any failure. Returns None only if the
        plan has empty speech and no error — in that case nothing is
        spoken and the loop returns to LISTENING.

        Never raises: every failure mode is caught and converted to a
        spoken message.
        """
        # Never let the previous cycle's plan leak into this one. If this
        # call fails, the executor must not re-run the last command.
        self.last_plan = None

        try:
            plan = self._provider.interpret(text)
        except LLMError as exc:
            self._log(text, "", [], "", "llm_error", 0, exc.spoken_message)
            self._publish_status(exc.spoken_message)
            return exc.spoken_message
        except Exception as exc:
            # A provider bug must not kill the listening thread.
            log.exception("LLM provider raised an unexpected error: %s", exc)
            self._log(text, "", [], "", "llm_error", 0, config.MSG_LLM_INVALID_RESPONSE)
            self._publish_status(config.MSG_LLM_INVALID_RESPONSE)
            return config.MSG_LLM_INVALID_RESPONSE

        # Validate the plan against the tool registry. A malformed plan
        # object (or a bug in validation) counts as an invalid response.
        try:
            result = validate_plan(plan, self._registry)
        except Exception as exc:
            log.exception("Plan validation raised: %s", exc)
            self._publish_status(config.MSG_LLM_INVALID_RESPONSE)
            return config.MSG_LLM_INVALID_RESPONSE

        if not result.valid:
            log.warning("LLM plan rejected: %s", result.reason)
            self._log(
                text,
                plan.raw_output,
                plan.steps,
                "",
                "rejected",
                plan.latency_ms,
                result.reason,
            )
            self._publish_status(config.MSG_LLM_INVALID_RESPONSE)
            return config.MSG_LLM_INVALID_RESPONSE

        # Remember the validated plan for the executor (Step 8).
        self.last_plan = plan

        # Determine the highest risk tier across all steps.
        risk_tier = self._max_risk_tier(plan.steps)

        # Log the successful command cycle.
        self._log(
            text,
            plan.raw_output,
            plan.steps,
            risk_tier,
            "success",
            plan.latency_ms,
        )

        # Publish what Jarvis heard on the HUD "heard" line so the user
        # sees the recognised command.
        if self._publish is not None:
            from core.listener import MessageEvent

            try:
                self._publish(
                    MessageEvent(text=text, slot="heard", kind="info")
                )
            except Exception:  # pragma: no cover - never crash
                pass

        return plan.speech or None

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _max_risk_tier(self, steps: list[dict]) -> str:
        """Return the highest risk tier among all plan steps.

        Order: blocked > confirm > safe. Unknown tools count as blocked.
        """
        from core.tools.risk import get_tier

        order = {"blocked": 3, "confirm": 2, "safe": 1}
        best = "safe"
        for step in steps:
            tier = get_tier(step.get("tool", ""))
            if order.get(tier, 0) > order.get(best, 0):
                best = tier
        return best

    def _log(
        self,
        recognized_text: str,
        raw_model_output: str,
        parsed_steps: list,
        risk_tier: str,
        outcome: str,
        latency_ms: int,
        spoken: str = "",
    ) -> None:
        """Log a command cycle through the optional logger. Never raises."""
        if self._logger is None:
            return
        try:
            self._logger.log(
                recognized_text=recognized_text,
                raw_model_output=raw_model_output,
                parsed_steps=parsed_steps,
                risk_tier=risk_tier,
                outcome=outcome,
                latency_ms=latency_ms,
            )
        except Exception:  # pragma: no cover - logging never crashes
            pass

    def _publish_status(self, message: str) -> None:
        """Publish a status message to the HUD. Never raises."""
        if self._publish is None:
            return
        from core.listener import MessageEvent

        try:
            self._publish(
                MessageEvent(text=message, slot="status", kind="error")
            )
        except Exception:  # pragma: no cover - never crash
            pass
