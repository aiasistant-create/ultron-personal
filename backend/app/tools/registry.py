"""AMBROSE Phase 1.3A Tool Registry.

Manages registration, discovery, schema export, and lookup of BaseTool implementations.
Enforces default-deny semantics: only explicitly registered tools can be retrieved.
Rejects duplicate tool registrations.
"""

from typing import Any

from app.tools.base import BaseTool


class ToolRegistry:
    """Central repository of registered tools for AMBROSE."""

    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        """Register a BaseTool instance in the registry.

        Raises:
            TypeError: If the tool does not inherit from BaseTool.
            ValueError: If the tool name is empty, invalid, or already registered.
        """
        if not isinstance(tool, BaseTool):
            raise TypeError(f"Registered tool must inherit from BaseTool, got {type(tool).__name__}")

        if not hasattr(tool, "name") or not isinstance(tool.name, str) or not tool.name.strip():
            raise ValueError("Tool must define a non-empty string 'name'")

        name = tool.name.strip()
        if name in self._tools:
            raise ValueError(f"Tool '{name}' is already registered in this registry.")

        self._tools[name] = tool

    def get_tool(self, name: str) -> BaseTool | None:
        """Look up a tool by its registered name.

        Returns:
            BaseTool instance if registered; otherwise None (default-deny).
        """
        if not isinstance(name, str):
            return None
        return self._tools.get(name.strip())

    def has_tool(self, name: str) -> bool:
        """Check whether a tool name is currently registered."""
        if not isinstance(name, str):
            return False
        return name.strip() in self._tools

    def list_tools(self) -> list[BaseTool]:
        """Return a list of all registered tool instances."""
        return list(self._tools.values())

    def get_tool_schemas(self) -> list[dict[str, Any]]:
        """Export standardized function-calling JSON schemas for all registered tools."""
        return [tool.to_openai_schema() for tool in self._tools.values()]

    def count(self) -> int:
        """Return the number of currently registered tools."""
        return len(self._tools)
