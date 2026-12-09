"""Structured command logger.

Appends one JSON object per command cycle to a log file. Never crashes
the app if writing fails.
"""

import json
from datetime import datetime
from pathlib import Path


class Logger:
    """Appends command-cycle records to a JSON lines file."""

    def __init__(self, log_path: Path) -> None:
        self.log_path = log_path

    def log(
        self,
        recognized_text: str,
        raw_model_output: str,
        parsed_steps: list,
        risk_tier: str,
        outcome: str,
        latency_ms: int,
    ) -> None:
        """Write one JSON record for a command cycle."""
        record = {
            "timestamp": datetime.now().isoformat(),
            "recognized_text": recognized_text,
            "raw_model_output": raw_model_output,
            "parsed_steps": parsed_steps,
            "risk_tier": risk_tier,
            "outcome": outcome,
            "latency_ms": latency_ms,
        }
        try:
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")
        except Exception:
            # Never crash the app if writing fails.
            pass
