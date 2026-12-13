"""Unit tests for the command logger (pure logic)."""

import json
from pathlib import Path

from core.logger import Logger


def test_logger_writes_and_reads_back_entry(tmp_path: Path) -> None:
    """A logged entry is appended as JSON lines and can be read back."""
    log_path = tmp_path / "commands.jsonl"
    logger = Logger(log_path)

    logger.log(
        recognized_text="open chrome",
        raw_model_output='{"speech": "Opening Chrome.", "steps": []}',
        parsed_steps=[{"tool": "open_app", "args": {"name": "chrome"}}],
        risk_tier="safe",
        outcome="ok",
        latency_ms=123,
    )

    lines = log_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1

    record = json.loads(lines[0])
    assert record["timestamp"]
    assert record["recognized_text"] == "open chrome"
    assert record["raw_model_output"] == '{"speech": "Opening Chrome.", "steps": []}'
    assert record["parsed_steps"] == [{"tool": "open_app", "args": {"name": "chrome"}}]
    assert record["risk_tier"] == "safe"
    assert record["outcome"] == "ok"
    assert record["latency_ms"] == 123


def test_logger_creates_missing_parent_directory(tmp_path: Path) -> None:
    """A nested log path is created instead of silently losing the record."""
    log_path = tmp_path / "missing" / "nested" / "commands.jsonl"
    logger = Logger(log_path)

    logger.log("hello", "", [], "safe", "ok", 1)

    assert log_path.exists()
    lines = log_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1


def test_logger_appends_multiple_entries(tmp_path: Path) -> None:
    """Multiple calls append multiple lines, one JSON object per cycle."""
    log_path = tmp_path / "commands.jsonl"
    logger = Logger(log_path)

    logger.log("one", "raw1", [], "safe", "ok", 10)
    logger.log("two", "raw2", [], "confirm", "refused", 20)

    lines = log_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["recognized_text"] == "one"
    assert json.loads(lines[1])["recognized_text"] == "two"
