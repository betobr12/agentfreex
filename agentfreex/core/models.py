"""Domain models for AgentFreeX."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class DevelopmentMode(str, Enum):
    """Operational mode of the agent."""
    PLAN = "plan"
    ACCEPT = "accept"
    AUTO = "auto"


@dataclass
class ToolCall:
    """Represents a tool invocation requested by the LLM."""
    name: str
    arguments: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolResult:
    """Represents the execution outcome of a tool."""
    tool_name: str
    content: str
    success: bool = True
    error: Optional[str] = None


@dataclass
class Message:
    """Represents a conversation message."""
    role: str
    content: str = ""
    name: Optional[str] = None
    tool_calls: Optional[List[Dict[str, Any]]] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to JSON-serializable dictionary."""
        data: Dict[str, Any] = {
            "role": self.role,
            "content": self.content
        }
        if self.name:
            data["name"] = self.name
        if self.tool_calls:
            data["tool_calls"] = self.tool_calls
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Message":
        """Instantiate from dictionary."""
        return cls(
            role=data.get("role", "user"),
            content=data.get("content", ""),
            name=data.get("name"),
            tool_calls=data.get("tool_calls"),
        )


@dataclass
class SessionMetadata:
    """Metadata describing a saved session."""
    id: str
    created_at: str
    updated_at: str
    model: str
    mode: DevelopmentMode
    preview: str
    message_count: int
    path: str


@dataclass
class ProjectMetadata:
    """Metadata describing a registered project."""
    name: str
    path: str
    registered_at: str


@dataclass
class BackupEntry:
    """Metadata describing a single timestamped backup snapshot."""
    backup_filename: str
    original_filename: str
    timestamp: str
    backup_path: str
    size_bytes: int = 0

