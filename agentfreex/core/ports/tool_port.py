"""Abstract Port for Tool Plugins."""

from abc import ABC, abstractmethod
from typing import Any, Callable, Dict, Optional, Tuple
from agentfreex.core.models import DevelopmentMode, ToolResult


class ToolPluginPort(ABC):
    """Port that every tool plugin must implement."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Unique identifier name of the tool."""
        pass

    @property
    @abstractmethod
    def description(self) -> str:
        """Detailed description of what the tool does."""
        pass

    @property
    @abstractmethod
    def callable_func(self) -> Callable[..., Any]:
        """Callable reference with exact type hints and docstring for LLM reflection."""
        pass

    @abstractmethod
    def check_safety(self, args: Dict[str, Any], mode: DevelopmentMode) -> Tuple[bool, Optional[str]]:
        """Validate whether the tool call is permitted under the given mode.

        Returns (is_permitted, error_message_if_blocked).
        """
        pass

    @abstractmethod
    def execute(self, args: Dict[str, Any]) -> ToolResult:
        """Execute the tool with provided arguments."""
        pass
