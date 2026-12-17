#!/usr/bin/env python3
"""AgentFreeX - Local AI Coding Agent

Architecture: Modular Plugin Architecture combined with Ports and Adapters (Hexagonal Architecture).
Entry Point & Composition Root.
"""

import os
import sys

# Auto-resolve virtual environment if dependencies are not in current interpreter (PEP 668)
try:
    import ollama
    import agentfreex
except ModuleNotFoundError:
    venv_python = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".venv", "bin", "python3")
    if os.path.exists(venv_python) and sys.executable != venv_python:
        os.execv(venv_python, [venv_python] + sys.argv)
    else:
        print("[ERROR] Required packages not found. Install with:")
        print("  python3 -m venv .venv")
        print("  .venv/bin/pip install ollama")
        print("And run with: ./.venv/bin/python3 local_agent.py")
        sys.exit(1)

from agentfreex.adapters.llm import OllamaAdapter
from agentfreex.adapters.search import DuckDuckGoSearchAdapter
from agentfreex.adapters.storage import FileBackupAdapter, JsonProjectStorageAdapter, JsonSessionStorageAdapter
from agentfreex.adapters.ui import CLIUIAdapter
from agentfreex.core.agent import AgentCore
from agentfreex.plugins import PluginRegistry
from agentfreex.plugins.builtins import ExecuteCommandPlugin, ModifyFilePlugin, ReadFilePlugin, WebSearchPlugin


def main():
    """Composition Root: Wires Adapters, Plugins, and Domain Core."""
    # 1. Initialize Adapters (Infrastructure)
    llm_adapter = OllamaAdapter()
    search_adapter = DuckDuckGoSearchAdapter()
    storage_adapter = JsonSessionStorageAdapter()
    project_storage_adapter = JsonProjectStorageAdapter()
    backup_adapter = FileBackupAdapter()
    ui_adapter = CLIUIAdapter()

    # 2. Initialize and Populate Plugin Registry
    plugin_registry = PluginRegistry()
    plugin_registry.register_plugin(ReadFilePlugin())
    plugin_registry.register_plugin(ModifyFilePlugin(backup_adapter=backup_adapter))
    plugin_registry.register_plugin(ExecuteCommandPlugin())
    # Web search starts disabled by default; enabled via /enable_internet
    plugin_registry.register_plugin(WebSearchPlugin(search_adapter=search_adapter), enabled=False)

    # 3. Instantiate Domain Core (Hexagon)
    agent = AgentCore(
        llm=llm_adapter,
        storage=storage_adapter,
        backup=backup_adapter,
        ui=ui_adapter,
        plugins=plugin_registry,
        project_storage=project_storage_adapter,
        search=search_adapter,
    )

    # 4. Run application
    agent.start()


if __name__ == "__main__":
    main()
