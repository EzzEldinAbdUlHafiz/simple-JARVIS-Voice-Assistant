"""Unit tests for the risk table (pure logic)."""

from core.tools.risk import get_tier

# Every planned tool name mapped to its expected tier. The LLM never decides
# risk; this table is authoritative.
EXPECTED_TIERS = {
    # safe - runs directly
    "open_app": "safe",
    "set_volume": "safe",
    "adjust_volume": "safe",
    "set_brightness": "safe",
    "web_search": "safe",
    "set_timer": "safe",
    "set_reminder": "safe",
    "get_time_date": "safe",
    "answer": "safe",
    "voice_note": "safe",
    "media_control": "safe",
    # confirm - asks the user first
    "close_app": "confirm",
    "type_text": "confirm",
}


def test_every_planned_tool_returns_correct_tier() -> None:
    """The risk table returns the correct tier for every planned tool name."""
    for tool_name, expected_tier in EXPECTED_TIERS.items():
        assert get_tier(tool_name) == expected_tier, f"{tool_name!r} should be {expected_tier}"


def test_unknown_tool_returns_blocked() -> None:
    """Unknown tools should be blocked."""
    assert get_tier("delete_files") == "blocked"
    assert get_tier("shutdown") == "blocked"
    assert get_tier("send_email") == "blocked"
    assert get_tier("nonexistent_tool") == "blocked"
