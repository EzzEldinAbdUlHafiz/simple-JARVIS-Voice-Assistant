"""Tests for core/tools/web.py — URL building and input validation."""

import core.tools.web as web


def test_build_search_url_encodes_query():
    """The query is URL-encoded into a Google search URL."""
    url = web._build_search_url("open chrome and search for youtube")
    assert url.startswith("https://www.google.com/search?q=")
    assert " " not in url  # spaces are encoded


def test_build_search_url_special_chars():
    """Special characters are percent-encoded."""
    url = web._build_search_url("a & b")
    assert "%26" in url


def test_web_search_requires_query():
    """web_search with no query refuses."""
    result = web.web_search({})
    assert result.startswith("Refused")

    result = web.web_search({"query": "   "})
    assert result.startswith("Refused")
