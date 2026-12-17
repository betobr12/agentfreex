import os
import tempfile
import unittest
from unittest.mock import patch
from agentfreex.core.models import DevelopmentMode, ProjectMetadata, ToolCall
from agentfreex.adapters.storage import FileBackupAdapter, JsonProjectStorageAdapter, JsonSessionStorageAdapter
from agentfreex.adapters.ui.cli_ui_adapter import CLIUIAdapter
from agentfreex.plugins.registry import PluginRegistry
from agentfreex.core.agent import AgentCore
from agentfreex.core.ports.llm_port import LLMPort


class MockLLM(LLMPort):
    def list_models(self):
        return ["qwen2.5-coder:7b", "deepseek-coder:6.7b", "llama3.1:8b"]

    def chat(self, model, messages, tools):
        from agentfreex.core.models import Message
        return Message(role="assistant", content="Hello test!"), []


class TestProjectsIntegration(unittest.TestCase):
    def setUp(self):
        self.orig_cwd = os.getcwd()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.projects_json = os.path.join(self.temp_dir.name, "projects.json")
        self.project_storage = JsonProjectStorageAdapter(storage_path=self.projects_json)
        self.session_storage = JsonSessionStorageAdapter()
        self.backup = FileBackupAdapter()
        self.ui = CLIUIAdapter()
        self.plugins = PluginRegistry()

        self.proj_a = os.path.join(self.temp_dir.name, "proj_a")
        self.proj_b = os.path.join(self.temp_dir.name, "proj_b")
        os.makedirs(self.proj_a, exist_ok=True)
        os.makedirs(self.proj_b, exist_ok=True)

    def tearDown(self):
        os.chdir(self.orig_cwd)
        self.temp_dir.cleanup()

    def test_ui_prompt_new_project(self):
        # User enters path, then alias
        with patch("builtins.input", side_effect=[self.proj_a, "alias_a"]):
            alias, path = self.ui.prompt_new_project_registration()
            self.assertEqual(alias, "alias_a")
            self.assertEqual(path, os.path.abspath(self.proj_a))

    def test_ui_prompt_project_selection_empty(self):
        # When no projects registered, delegates to registration
        with patch("builtins.input", side_effect=[self.proj_a, "alias_a"]):
            alias, path = self.ui.prompt_project_selection([])
            self.assertEqual(alias, "alias_a")
            self.assertEqual(path, os.path.abspath(self.proj_a))

    def test_ui_prompt_project_selection_existing(self):
        projects = [
            ProjectMetadata(name="alpha", path=self.proj_a, registered_at="now"),
            ProjectMetadata(name="beta", path=self.proj_b, registered_at="now"),
        ]
        # Choose 2 (beta)
        with patch("builtins.input", side_effect=["2"]):
            alias, path = self.ui.prompt_project_selection(projects)
            self.assertEqual(alias, "beta")
            self.assertEqual(path, self.proj_b)

        # Choose + (new)
        with patch("builtins.input", side_effect=["+", self.proj_a, "new_alias"]):
            alias, path = self.ui.prompt_project_selection(projects)
            self.assertEqual(alias, "new_alias")

    def test_ui_prompt_project_management(self):
        projects = [
            ProjectMetadata(name="alpha", path=self.proj_a, registered_at="now"),
            ProjectMetadata(name="beta", path=self.proj_b, registered_at="now"),
        ]
        # Switch to 2
        with patch("builtins.input", side_effect=["2"]):
            action, payload = self.ui.prompt_project_management(projects, self.proj_a)
            self.assertEqual(action, "switch")
            self.assertEqual(payload.name, "beta")

        # Stay
        with patch("builtins.input", side_effect=[""]):
            action, payload = self.ui.prompt_project_management(projects, self.proj_a)
            self.assertEqual(action, "stay")

        # Add
        with patch("builtins.input", side_effect=["+"]):
            action, payload = self.ui.prompt_project_management(projects, self.proj_a)
            self.assertEqual(action, "add")

        # Remove by number
        with patch("builtins.input", side_effect=["-", "1"]):
            action, payload = self.ui.prompt_project_management(projects, self.proj_a)
            self.assertEqual(action, "remove")
            self.assertEqual(payload, "alpha")

        # Remove by name
        with patch("builtins.input", side_effect=["-", "beta"]):
            action, payload = self.ui.prompt_project_management(projects, self.proj_a)
            self.assertEqual(action, "remove")
            self.assertEqual(payload, "beta")

    def test_agent_core_with_projects_flow(self):
        # Pre-register a project
        self.project_storage.register_project("AlphaProject", self.proj_a)

        agent = AgentCore(
            llm=MockLLM(),
            storage=self.session_storage,
            backup=self.backup,
            ui=self.ui,
            plugins=self.plugins,
            project_storage=self.project_storage,
        )

        # Sequence:
        # prompt_model -> 1
        # prompt_project_selection -> 1 (select AlphaProject)
        # prompt_mode -> 1 (Plan mode)
        # prompt_user_input -> /projects
        # prompt_project_management -> + (add new project)
        # prompt_new_project_registration -> enter path proj_b, enter alias BetaProject
        # prompt_user_input -> exit
        inputs = [
            "1",                  # model
            "1",                  # project selection
            "1",                  # mode
            "/projects",          # command
            "+",                  # add project
            self.proj_b,          # path
            "BetaProject",        # alias
            "exit",               # exit
        ]

        with patch("builtins.input", side_effect=inputs):
            agent.start()

        # Check agent switched to BetaProject
        self.assertEqual(agent.project_dir, os.path.abspath(self.proj_b))
        # Check both projects are in storage
        projects = self.project_storage.list_projects()
        self.assertEqual(len(projects), 2)
        names = {p.name for p in projects}
        self.assertIn("AlphaProject", names)
        self.assertIn("BetaProject", names)

    def test_prompt_model_switch(self):
        models = ["qwen2.5-coder:7b", "llama3.1:8b"]
        # Enter to keep current
        with patch("builtins.input", side_effect=[""]):
            chosen = self.ui.prompt_model_switch(models, "qwen2.5-coder:7b")
            self.assertEqual(chosen, "qwen2.5-coder:7b")

        # Select 2 to switch
        with patch("builtins.input", side_effect=["2"]):
            chosen = self.ui.prompt_model_switch(models, "qwen2.5-coder:7b")
            self.assertEqual(chosen, "llama3.1:8b")

    def test_agent_core_models_command(self):
        self.project_storage.register_project("AlphaProject", self.proj_a)

        agent = AgentCore(
            llm=MockLLM(),
            storage=self.session_storage,
            backup=self.backup,
            ui=self.ui,
            plugins=self.plugins,
            project_storage=self.project_storage,
        )

        inputs = [
            "1",          # model (qwen2.5-coder:7b)
            "1",          # project selection
            "1",          # mode
            "/models",    # switch model command
            "2",          # choose deepseek-coder:6.7b
            "exit",       # exit
        ]

        with patch("builtins.input", side_effect=inputs):
            agent.start()

        self.assertEqual(agent.model, "deepseek-coder:6.7b")

    def test_prompt_tool_approval_ignores_empty_enter(self):
        # Empty Enter should re-prompt instead of silently denying
        with patch("builtins.input", side_effect=["", "y"]):
            approved = self.ui.prompt_tool_approval("modify_file", {"filepath": "index.html", "content": "x" * 500})
            self.assertTrue(approved)

        with patch("builtins.input", side_effect=["", "n"]):
            denied = self.ui.prompt_tool_approval("modify_file", {"filepath": "index.html", "content": "hi"})
            self.assertFalse(denied)

    def test_accept_mode_dispatch_triggers_prompt_tool_approval(self):
        from agentfreex.plugins.builtins import ModifyFilePlugin
        from agentfreex.plugins.registry import PluginRegistry

        reg = PluginRegistry()
        reg.register_plugin(ModifyFilePlugin())
        target = os.path.join(self.proj_a, "accept_test.txt")
        tc = ToolCall(name="modify_file", arguments={"filepath": target, "content": "approved content"})

        with patch("builtins.input", side_effect=["y"]):
            res = reg.dispatch(tc, DevelopmentMode.ACCEPT, self.ui)

        self.assertIn("Successfully wrote", res)
        self.assertTrue(os.path.exists(target))

    def test_prompt_user_input_shows_active_mode(self):
        with patch("builtins.input", return_value="hello") as mock_input:
            self.ui.prompt_user_input(internet_enabled=False, mode=DevelopmentMode.ACCEPT)
            prompt_str = mock_input.call_args[0][0]
            self.assertIn("User", prompt_str)
            self.assertIn("ACCEPT", prompt_str)
            self.assertNotIn("Internet ON", prompt_str)

        with patch("builtins.input", return_value="hi") as mock_input:
            self.ui.prompt_user_input(internet_enabled=True, mode=DevelopmentMode.AUTO)
            prompt_str = mock_input.call_args[0][0]
            self.assertIn("AUTO", prompt_str)
            self.assertIn("Internet ON", prompt_str)


if __name__ == "__main__":
    unittest.main()
