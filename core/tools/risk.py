"""Fixed risk table.

Maps tool name to tier: safe, confirm, or blocked. The LLM never decides
risk; this table is authoritative.
"""

from config import RISK_TABLE


def get_tier(tool_name: str) -> str:
    """Return the risk tier for a tool name.

    Returns "blocked" for unknown tools.
    """
    return RISK_TABLE.get(tool_name, "blocked")
