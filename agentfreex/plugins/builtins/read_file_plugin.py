"""Built-in tool plugin: read_file."""

import os
from typing import Any, Callable, Dict, Optional, Tuple
from agentfreex.core.models import DevelopmentMode, ToolResult
from agentfreex.plugins.base import BaseToolPlugin


def read_file(filepath: str) -> str:
    """Reads and returns the content of a file from disk.

    Args:
        filepath (str): The path to the file to be read.

    Returns:
        str: The content of the file, or an error message if not found.
    """
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return f"Error: File '{filepath}' not found."
    except Exception as e:
        return f"Error reading file '{filepath}': {e}"


class ReadFilePlugin(BaseToolPlugin):
    """Tool plugin for reading file contents safely."""

    @property
    def name(self) -> str:
        return "read_file"

    @property
    def description(self) -> str:
        return "Reads and returns the content of a file from disk."

    @property
    def callable_func(self) -> Callable[..., Any]:
        return read_file

    def check_safety(self, args: Dict[str, Any], mode: DevelopmentMode) -> Tuple[bool, Optional[str]]:
        # Read operations are safe across all modes
        return True, None

    def execute(self, args: Dict[str, Any]) -> ToolResult:
        filepath = (
            args.get("filepath")
            or args.get("file_path")
            or args.get("path")
            or args.get("filename")
            or ""
        )
        if not filepath:
            return ToolResult(tool_name=self.name, content="Error: 'filepath' argument is required.", success=False)
        output = read_file(str(filepath))
        return ToolResult(tool_name=self.name, content=output, success=not output.startswith("Error:"))
