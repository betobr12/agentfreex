"""Built-in tool plugins."""

from agentfreex.plugins.builtins.read_file_plugin import ReadFilePlugin, read_file
from agentfreex.plugins.builtins.modify_file_plugin import ModifyFilePlugin, modify_file
from agentfreex.plugins.builtins.execute_command_plugin import ExecuteCommandPlugin, execute_command
from agentfreex.plugins.builtins.web_search_plugin import WebSearchPlugin, web_search

__all__ = [
    "ReadFilePlugin",
    "ModifyFilePlugin",
    "ExecuteCommandPlugin",
    "WebSearchPlugin",
    "read_file",
    "modify_file",
    "execute_command",
    "web_search",
]
