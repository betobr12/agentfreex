"""Base implementation for tool plugins."""

from abc import abstractmethod
from typing import Any, Callable, Dict, Optional, Tuple
from agentfreex.core.models import DevelopmentMode, ToolResult
from agentfreex.core.ports.tool_port import ToolPluginPort


class BaseToolPlugin(ToolPluginPort):
    """Abstract base class for all AgentFreeX tool plugins."""

    def check_safety(self, args: Dict[str, Any], mode: DevelopmentMode) -> Tuple[bool, Optional[str]]:
        """Default safety check allows all tools unless overridden."""
        return True, None
