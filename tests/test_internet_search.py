import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from agentfreex.core.models import DevelopmentMode, ToolCall
from agentfreex.core.ports.search_port import SearchPort
from agentfreex.adapters.search.duckduckgo_search_adapter import DuckDuckGoSearchAdapter
from agentfreex.plugins.builtins.web_search_plugin import WebSearchPlugin
from agentfreex.plugins.registry import PluginRegistry
from agentfreex.core.agent import AgentCore
from agentfreex.adapters.storage import FileBackupAdapter, JsonProjectStorageAdapter, JsonSessionStorageAdapter
from agentfreex.adapters.ui.cli_ui_adapter import CLIUIAdapter
from agentfreex.core.ports.llm_port import LLMPort


class MockSearchAdapter(SearchPort):
    def __init__(self, canned_results=None):
        self.canned_results = canned_results if canned_results is not None else [
            {"title": "Python Doc", "href": "https://python.org", "body": "Official Python documentation."},
            {"title": "FastAPI", "href": "https://fastapi.tiangolo.com", "body": "FastAPI framework."},
        ]

    def search(self, query: str, max_results: int = 5):
        if not query:
            return []
        return self.canned_results[:max_results]


class MockLLM(LLMPort):
    def list_models(self):
        return ["qwen2.5-coder:7b"]

    def chat(self, model, messages, tools):
        from agentfreex.core.models import Message
        return Message(role="assistant", content="Response"), []


class TestWebSearch(unittest.TestCase):
    def test_duckduckgo_search_adapter_empty_query(self):
        adapter = DuckDuckGoSearchAdapter()
        self.assertEqual(adapter.search(""), [])
        self.assertEqual(adapter.search("   "), [])

    def test_web_search_plugin_metadata(self):
        plugin = WebSearchPlugin(search_adapter=MockSearchAdapter())
        self.assertEqual(plugin.name, "web_search")
        self.assertIn("DuckDuckGo", plugin.description)
        self.assertIsNotNone(plugin.callable_func)

        # Safety check allowed across modes
        safe, _ = plugin.check_safety({"query": "python"}, DevelopmentMode.PLAN)
        self.assertTrue(safe)
        safe, _ = plugin.check_safety({"query": "python"}, DevelopmentMode.AUTO)
        self.assertTrue(safe)

    def test_web_search_plugin_execution(self):
        plugin = WebSearchPlugin(search_adapter=MockSearchAdapter())

        # Empty query
        res = plugin.execute({})
        self.assertFalse(res.success)
        self.assertIn("required", res.content)

        # Valid query
        res = plugin.execute({"query": "python web framework", "max_results": 2})
        self.assertTrue(res.success)
        self.assertIn("Python Doc", res.content)
        self.assertIn("https://python.org", res.content)
        self.assertIn("FastAPI", res.content)

    def test_plugin_registry_enable_disable(self):
        registry = PluginRegistry()
        plugin = WebSearchPlugin(search_adapter=MockSearchAdapter())
        registry.register_plugin(plugin, enabled=False)

        # Starts disabled
        self.assertFalse(registry.is_plugin_enabled("web_search"))
        self.assertEqual(registry.get_callable_tools(), [])

        # Dispatch blocked
        ui = CLIUIAdapter()
        tc = ToolCall(name="web_search", arguments={"query": "test"})
        res = registry.dispatch(tc, DevelopmentMode.AUTO, ui)
        self.assertIn("disabled", res)

        # Enable
        registry.set_plugin_enabled("web_search", True)
        self.assertTrue(registry.is_plugin_enabled("web_search"))
        self.assertEqual(len(registry.get_callable_tools()), 1)

        # Dispatch works
        res = registry.dispatch(tc, DevelopmentMode.AUTO, ui)
        self.assertIn("Python Doc", res)

    def test_agent_core_internet_commands(self):
        orig_cwd = os.getcwd()
        temp_dir = tempfile.TemporaryDirectory()
        try:
            proj_dir = os.path.join(temp_dir.name, "proj")
            os.makedirs(proj_dir, exist_ok=True)
            proj_storage = JsonProjectStorageAdapter(storage_path=os.path.join(temp_dir.name, "projects.json"))
            proj_storage.register_project("TestProj", proj_dir)

            registry = PluginRegistry()
            search_adapter = MockSearchAdapter()
            web_plugin = WebSearchPlugin(search_adapter=search_adapter)
            registry.register_plugin(web_plugin, enabled=False)

            agent = AgentCore(
                llm=MockLLM(),
                storage=JsonSessionStorageAdapter(),
                backup=FileBackupAdapter(),
                ui=CLIUIAdapter(),
                plugins=registry,
                project_storage=proj_storage,
            )

            inputs = [
                "1",                  # model
                "1",                  # select TestProj
                "1",                  # plan mode
                "/enable_internet",   # enable
                "/status",            # status check
                "/disable_internet",  # disable
                "/internet",          # toggle -> enabled
                "exit",               # exit
            ]

            with patch("builtins.input", side_effect=inputs):
                agent.start()

            # Final state should be enabled (toggled from disabled)
            self.assertTrue(agent.internet_enabled)
            self.assertTrue(registry.is_plugin_enabled("web_search"))
        finally:
            os.chdir(orig_cwd)
            temp_dir.cleanup()

    def test_agent_core_seek_command(self):
        orig_cwd = os.getcwd()
        temp_dir = tempfile.TemporaryDirectory()
        try:
            proj_dir = os.path.join(temp_dir.name, "proj")
            os.makedirs(proj_dir, exist_ok=True)
            proj_storage = JsonProjectStorageAdapter(storage_path=os.path.join(temp_dir.name, "projects.json"))
            proj_storage.register_project("TestProj", proj_dir)

            registry = PluginRegistry()
            search_adapter = MockSearchAdapter()
            web_plugin = WebSearchPlugin(search_adapter=search_adapter)
            registry.register_plugin(web_plugin, enabled=False)

            agent = AgentCore(
                llm=MockLLM(),
                storage=JsonSessionStorageAdapter(),
                backup=FileBackupAdapter(),
                ui=CLIUIAdapter(),
                plugins=registry,
                project_storage=proj_storage,
            )

            # Test running /seek without args prompts interactively, auto-enables internet, and queries DuckDuckGo
            inputs = [
                "1",                  # model
                "1",                  # select TestProj
                "1",                  # plan mode
                "/seek",              # seek command alone
                "Pop OS 24.04",       # interactive query input
                "exit",               # exit
            ]

            with patch("builtins.input", side_effect=inputs):
                agent.start()

            self.assertTrue(agent.internet_enabled)
            # Last message should contain live search results
            user_msgs = [m for m in agent.messages if m.get("role") == "user"]
            self.assertTrue(any("live DuckDuckGo web search results" in m.get("content", "") for m in user_msgs))
        finally:
            os.chdir(orig_cwd)
            temp_dir.cleanup()


if __name__ == "__main__":
    unittest.main()
