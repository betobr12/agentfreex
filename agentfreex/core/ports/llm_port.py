"""Abstract Port for LLM interactions."""

from abc import ABC, abstractmethod
from typing import Any, Callable, Dict, List, Optional
from agentfreex.core.models import Message, ToolCall


class LLMPort(ABC):
    """Port for Large Language Model communication."""

    @abstractmethod
    def list_models(self) -> List[str]:
        """Fetch available models from the local LLM runtime."""
        pass

    @abstractmethod
    def chat(
        self,
        model: str,
        messages: List[Dict[str, Any]],
        tools: List[Callable[..., Any]],
    ) -> tuple[Message, List[ToolCall]]:
        """Send messages and tools to LLM and return the assistant message and extracted tool calls."""
        pass
