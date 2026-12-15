"""Built-in tool plugin: execute_command."""

import subprocess
from typing import Any, Callable, Dict, Optional, Tuple
from agentfreex.core.models import DevelopmentMode, ToolResult
from agentfreex.core.safety import check_destructive_command, format_blocked_message
from agentfreex.plugins.base import BaseToolPlugin


def execute_command(command: str) -> str:
    """Executes a shell command in the terminal and returns its output.

    Args:
        command (str): The shell command line string to execute.

    Returns:
        str: The standard output if successful, or combined stdout/stderr upon failure.
    """
    is_blocked, rule = check_destructive_command(command)
    if is_blocked and rule is not None:
        return format_blocked_message(command, rule)

    try:
        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
        if result.returncode == 0:
            return result.stdout if result.stdout else "Command executed successfully (no output)."
        error_msg = f"Command failed with exit code {result.returncode}."
        if result.stdout:
            error_msg += f"\n[STDOUT]:\n{result.stdout}"
        if result.stderr:
            error_msg += f"\n[STDERR]:\n{result.stderr}"
        return error_msg
    except subprocess.TimeoutExpired:
        return "Error: Command timed out after 60 seconds."
    except Exception as e:
        return f"Error executing command: {e}"


class ExecuteCommandPlugin(BaseToolPlugin):
    """Tool plugin for terminal command execution with safety enforcement."""

    @property
    def name(self) -> str:
        return "execute_command"

    @property
    def description(self) -> str:
        return "Executes a shell command in the terminal and returns its output."

    @property
    def callable_func(self) -> Callable[..., Any]:
        return execute_command

    def check_safety(self, args: Dict[str, Any], mode: DevelopmentMode) -> Tuple[bool, Optional[str]]:
        cmd = str(args.get("command", "")) if isinstance(args, dict) else str(args)

        # Always block 'never execute' destructive commands in ALL modes (PLAN, ACCEPT, AUTO)
        is_blocked, rule = check_destructive_command(cmd)
        if is_blocked and rule is not None:
            return False, format_blocked_message(cmd, rule)

        if mode == DevelopmentMode.PLAN:
            unsafe_keywords = ["rm", "sudo", ">", "git push"]
            cmd_lower = cmd.lower()
            if any(keyword in cmd_lower or keyword in cmd for keyword in unsafe_keywords):
                return False, "Error: This command is blocked in Plan Mode."
        return True, None

    def execute(self, args: Dict[str, Any]) -> ToolResult:
        cmd = args.get("command", "")
        if not cmd:
            return ToolResult(tool_name=self.name, content="Error: 'command' argument is required.", success=False)
        output = execute_command(str(cmd))
        is_ok = not (output.startswith("Error:") or output.startswith("BLOCKED"))
        return ToolResult(tool_name=self.name, content=output, success=is_ok)
