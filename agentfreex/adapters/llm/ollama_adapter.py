"""Ollama LLM Adapter implementing LLMPort."""

import json
from typing import Any, Callable, Dict, List, Tuple
import ollama

from agentfreex.core.models import Message, ToolCall
from agentfreex.core.parsers import extract_tool_calls_from_text, extract_files_from_markdown
from agentfreex.core.ports.llm_port import LLMPort


def _to_serializable(msg: Any) -> Any:
    """Ensure message structures and Pydantic models are serializable to JSON."""
    if hasattr(msg, "model_dump"):
        return msg.model_dump(exclude_none=True)
    if hasattr(msg, "dict") and callable(getattr(msg, "dict")):
        return msg.dict()
    if isinstance(msg, dict):
        cleaned = {}
        for k, v in msg.items():
            if hasattr(v, "model_dump"):
                cleaned[k] = v.model_dump(exclude_none=True)
            elif hasattr(v, "dict") and callable(getattr(v, "dict")):
                cleaned[k] = v.dict()
            elif isinstance(v, list):
                cleaned[k] = [_to_serializable(item) for item in v]
            else:
                cleaned[k] = v
        return cleaned
    return msg


class OllamaAdapter(LLMPort):
    """Adapter for interacting with local Ollama runtime."""

    def list_models(self) -> List[str]:
        try:
            response = ollama.list()
            raw_models = response.get("models", []) if isinstance(response, dict) else getattr(response, "models", [])
        except Exception as e:
            raise RuntimeError(f"Could not connect to Ollama daemon: {e}") from e

        model_names = []
        for item in raw_models:
            name = getattr(item, "model", None) or getattr(item, "name", None)
            if not name and isinstance(item, dict):
                name = item.get("model") or item.get("name")
            if name:
                model_names.append(name)
        return model_names

    def chat(
        self,
        model: str,
        messages: List[Dict[str, Any]],
        tools: List[Callable[..., Any]],
    ) -> Tuple[Message, List[ToolCall]]:
        try:
            response = ollama.chat(
                model=model,
                messages=messages,
                tools=tools,
            )
        except Exception as e:
            raise RuntimeError(f"Ollama chat call failed: {e}") from e

        response_message = response.get("message") if isinstance(response, dict) else getattr(response, "message", None)
        raw_tool_calls = getattr(response_message, "tool_calls", None)
        if not raw_tool_calls and isinstance(response_message, dict):
            raw_tool_calls = response_message.get("tool_calls")

        extracted_calls: List[ToolCall] = []

        if raw_tool_calls:
            for tc in raw_tool_calls:
                if hasattr(tc, "function"):
                    name = tc.function.name
                    args = tc.function.arguments
                elif isinstance(tc, dict) and "function" in tc:
                    name = tc["function"].get("name", "")
                    args = tc["function"].get("arguments", {})
                else:
                    name = getattr(tc, "name", "")
                    args = getattr(tc, "arguments", {})

                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except Exception:
                        pass
                extracted_calls.append(ToolCall(name=name, arguments=args or {}))

        # Content extraction
        content = (
            getattr(response_message, "content", "")
            if not isinstance(response_message, dict)
            else response_message.get("content", "")
        )

        # Fallback for text-formatted tool calls
        if not extracted_calls:
            fallback_calls = extract_tool_calls_from_text(content)
            if fallback_calls:
                extracted_calls = fallback_calls

        domain_message = Message(
            role="assistant",
            content=content,
            tool_calls=_to_serializable(raw_tool_calls) if raw_tool_calls else None,
        )
        return domain_message, extracted_calls
