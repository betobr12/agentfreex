"""Built-in tool plugin: modify_file with placeholder shield and backup support."""

import os
from typing import Any, Callable, Dict, Optional, Tuple
from agentfreex.core.models import DevelopmentMode, ToolResult
from agentfreex.core.ports.storage_port import BackupPort
from agentfreex.plugins.base import BaseToolPlugin


def is_suspicious_placeholder(content: str) -> bool:
    """Check if content appears to be an illustrative placeholder or truncated ellipsis snippet."""
    stripped = content.strip()
    placeholders = [
        "...", "/* ... */", "// ...", "# ...", "<!-- ... -->",
        "<html>...</html>", "{...}", "/* existing code */",
        "// existing code", "# existing code", "<!-- existing code -->",
    ]
    if stripped.lower() in [p.lower() for p in placeholders]:
        return True
    if len(stripped) < 30 and "..." in stripped:
        return True
    return False


def modify_file(filepath: str, content: str) -> str:
    """Creates or overwrites a file with the specified content, creating directories if needed.

    Args:
        filepath (str): The path to the file to modify or create.
        content (str): The content to write into the file.

    Returns:
        str: Success confirmation or error message.
    """
    if is_suspicious_placeholder(content):
        return (
            f"Error: Write operation rejected! Content appears to be placeholder text ({content.strip()}). "
            "modify_file overwrites the entire file; you must provide the complete file content."
        )

    try:
        parent_dir = os.path.dirname(filepath)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)
        return f"Successfully wrote to {filepath}"
    except Exception as e:
        return f"Error writing to file '{filepath}': {e}"


class ModifyFilePlugin(BaseToolPlugin):
    """Tool plugin for writing and editing files with safety checks and backups."""

    def __init__(self, backup_adapter: Optional[BackupPort] = None):
        self.backup_adapter = backup_adapter

    @property
    def name(self) -> str:
        return "modify_file"

    @property
    def description(self) -> str:
        return "Creates or overwrites a file with the specified content, creating directories if needed."

    @property
    def callable_func(self) -> Callable[..., Any]:
        return modify_file

    def check_safety(self, args: Dict[str, Any], mode: DevelopmentMode) -> Tuple[bool, Optional[str]]:
        if mode == DevelopmentMode.PLAN:
            return False, "Error: Write operations are blocked in Plan Mode."
        return True, None

    def execute(self, args: Dict[str, Any]) -> ToolResult:
        filepath = (
            args.get("filepath")
            or args.get("file_path")
            or args.get("path")
            or args.get("filename")
            or ""
        )
        content = args.get("content", "")

        if not filepath:
            return ToolResult(tool_name=self.name, content="Error: 'filepath' argument is required.", success=False)

        # Trigger automatic backup if file exists
        if self.backup_adapter and os.path.exists(filepath):
            self.backup_adapter.backup_file(str(filepath))

        output = modify_file(str(filepath), str(content))
        is_success = output.startswith("Successfully wrote")
        return ToolResult(tool_name=self.name, content=output, success=is_success)
