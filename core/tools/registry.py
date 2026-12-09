"""Tool registry.

Each tool is registered with a name, typed argument schema, description
and handler. The LLM can only choose from the registry.
"""

from dataclasses import dataclass


@dataclass
class Tool:
    """A registered assistant tool."""

    name: str
    schema: dict
    description: str
    handler: callable


class Registry:
    """Holds the set of available tools."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        """Register a tool by name."""
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        """Return a tool by name, or None if unknown."""
        return self._tools.get(name)

    def names(self) -> list[str]:
        """Return all registered tool names."""
        return list(self._tools.keys())
