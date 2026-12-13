"""Web search tool.

Handler is called by the executor with ``arguments: dict`` and must return
a ``str`` result. It never raises.
"""

from __future__ import annotations

import logging
import urllib.parse

# Lazy import keeps module import light; webbrowser is stdlib.
log = logging.getLogger(__name__)


def _build_search_url(query: str) -> str:
    """Build a URL-encoded default-browser search URL."""
    encoded = urllib.parse.quote(query.strip())
    return f"https://www.google.com/search?q={encoded}"


def web_search(arguments: dict) -> str:
    """Open the default browser with a search URL for the given query.

    Expected arguments: {"query": "..."}
    Returns a status string describing success or failure.
    """
    query = arguments.get("query", "")
    if not query or not query.strip():
        return "Refused: no search query provided."

    url = _build_search_url(query)
    try:
        import webbrowser
        opened = webbrowser.open(url, new=1, autoraise=True)
        if opened:
            log.info("Web search: %s", query)
            return f"Searching for {query}."
        return "Error: the browser did not open the search."
    except Exception as exc:  # pragma: no cover - defensive
        log.exception("Failed to open web search")
        return f"Error: could not search ({exc})."
