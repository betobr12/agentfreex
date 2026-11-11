"""Modular Plugin Registry for discovering and executing tools."""

from typing import Any, Callable, Dict, List, Optional
from agentfreex.core.models import DevelopmentMode, ToolCall, ToolResult
from agentfreex.core.ports.tool_port import ToolPluginPort
from agentfreex.core.ports.ui_port import UIPort


class PluginRegistry:
    """Registry coordinating dynamic tool plugins and enforcing execution policies."""

    def __init__(self):
        self._plugins: Dict[str, ToolPluginPort] = {}

    def register_plugin(self, plugin: ToolPluginPort) -> None:
        """Register a new tool plugin."""
        self._plugins[plugin.name] = plugin

    def get_plugin(self, name: str) -> Optional[ToolPluginPort]:
        """Look up a tool plugin by its name."""
        return self._plugins.get(name)

    def get_callable_tools(self) -> List[Callable[..., Any]]:
        """Return list of tool callables formatted for LLM schema extraction."""
        return [p.callable_func for p in self._plugins.values()]

    def list_plugin_names(self) -> List[str]:
        """Return names of all registered plugins."""
        return list(self._plugins.keys())

    def dispatch(
        self,
        tool_call: ToolCall,
        mode: DevelopmentMode,
        ui: UIPort,
    ) -> str:
        """Enforce safety rules, request user confirmation if needed, and execute tool."""
        plugin = self.get_plugin(tool_call.name)
        if not plugin:
            return f"Error: Tool '{tool_call.name}' is not recognized."

        # 1. Safety check
        is_safe, safety_error = plugin.check_safety(tool_call.arguments, mode)
        if not is_safe:
            return safety_error or "Error: Tool execution blocked by safety policy."

        # 2. Mode enforcement
        if mode == DevelopmentMode.PLAN:
            # Safe tools in Plan Mode run directly
            res = plugin.execute(tool_call.arguments)
            return res.content

        if mode == DevelopmentMode.ACCEPT:
            approved = ui.prompt_tool_approval(tool_call.name, tool_call.arguments)
            if not approved:
                return "User denied the execution of this tool."
            res = plugin.execute(tool_call.arguments)
            return res.content

        if mode == DevelopmentMode.AUTO:
            ui.render_message(f"Executing: {tool_call.name}", level="auto")
            res = plugin.execute(tool_call.arguments)
            return res.content

        return f"Error: Unknown mode '{mode}'."
