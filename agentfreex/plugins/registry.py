"""Modular Plugin Registry for discovering and executing tools."""

from typing import Any, Callable, Dict, List, Optional
from agentfreex.core.models import DevelopmentMode, ToolCall, ToolResult
from agentfreex.core.ports.tool_port import ToolPluginPort
from agentfreex.core.ports.ui_port import UIPort


class PluginRegistry:
    """Registry coordinating dynamic tool plugins and enforcing execution policies."""

    def __init__(self):
        self._plugins: Dict[str, ToolPluginPort] = {}
        self._disabled: set = set()

    def register_plugin(self, plugin: ToolPluginPort, enabled: bool = True) -> None:
        """Register a new tool plugin."""
        self._plugins[plugin.name] = plugin
        if not enabled:
            self._disabled.add(plugin.name)
        else:
            self._disabled.discard(plugin.name)

    def set_plugin_enabled(self, name: str, enabled: bool) -> None:
        """Enable or disable a tool plugin dynamically."""
        if enabled:
            self._disabled.discard(name)
        else:
            self._disabled.add(name)

    def is_plugin_enabled(self, name: str) -> bool:
        """Check if a plugin is currently enabled."""
        return name in self._plugins and name not in self._disabled

    def get_plugin(self, name: str) -> Optional[ToolPluginPort]:
        """Look up a tool plugin by its name."""
        return self._plugins.get(name)

    def get_callable_tools(self) -> List[Callable[..., Any]]:
        """Return list of enabled tool callables formatted for LLM schema extraction."""
        return [p.callable_func for name, p in self._plugins.items() if name not in self._disabled]

    def list_plugin_names(self, only_enabled: bool = False) -> List[str]:
        """Return names of registered plugins."""
        if only_enabled:
            return [name for name in self._plugins.keys() if name not in self._disabled]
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

        if not self.is_plugin_enabled(tool_call.name):
            if tool_call.name == "web_search":
                return "Error: Internet access is currently disabled. Use /enable_internet to allow DuckDuckGo web searches."
            return f"Error: Tool '{tool_call.name}' is currently disabled."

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
