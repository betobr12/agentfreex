import os
import tempfile
import time
import unittest
from unittest.mock import patch
from agentfreex.adapters.storage import FileBackupAdapter, JsonProjectStorageAdapter, JsonSessionStorageAdapter
from agentfreex.adapters.ui.cli_ui_adapter import CLIUIAdapter
from agentfreex.core.agent import AgentCore
from agentfreex.core.models import Message
from agentfreex.core.ports.llm_port import LLMPort
from agentfreex.plugins.registry import PluginRegistry


class StubLLM(LLMPort):
    def list_models(self):
        return ["qwen2.5-coder:7b"]

    def chat(self, model, messages, tools):
        return Message(role="assistant", content="OK"), []


class TestLineOfTime(unittest.TestCase):
    def setUp(self):
        self.orig_cwd = os.getcwd()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.proj_dir = os.path.join(self.temp_dir.name, "proj")
        os.makedirs(self.proj_dir, exist_ok=True)
        os.chdir(self.proj_dir)

    def tearDown(self):
        os.chdir(self.orig_cwd)
        self.temp_dir.cleanup()

    def test_list_backups_and_restore_entry(self):
        backup_dir = os.path.join(self.proj_dir, ".agent_backups")
        os.makedirs(backup_dir, exist_ok=True)
        adapter = FileBackupAdapter(backups_dir=backup_dir)

        # Create 3 timestamped backups and a .latest.bak duplicate (should be excluded)
        snapshots = [
            ("app.py_20261217_100000.bak", "v1", 1000.0),
            ("app.py_20261217_100500.bak", "v2", 2000.0),
            ("app.py_20261217_101000.bak", "v3", 3000.0),
            ("app.py.latest.bak", "v3", 3000.0),
        ]
        for fname, content, mtime in snapshots:
            p = os.path.join(backup_dir, fname)
            with open(p, "w", encoding="utf-8") as f:
                f.write(content)
            os.utime(p, (mtime, mtime))

        all_entries = adapter.list_backups()
        self.assertEqual(len(all_entries), 3)
        # Newest first
        self.assertEqual(all_entries[0].backup_filename, "app.py_20261217_101000.bak")
        self.assertEqual(all_entries[0].original_filename, "app.py")
        self.assertEqual(all_entries[1].backup_filename, "app.py_20261217_100500.bak")
        self.assertEqual(all_entries[2].backup_filename, "app.py_20261217_100000.bak")

        # Limit parameter
        limited = adapter.list_backups(limit=2)
        self.assertEqual(len(limited), 2)

        # Restore v1 (index 2)
        with open(os.path.join(self.proj_dir, "app.py"), "w", encoding="utf-8") as f:
            f.write("broken_v4")

        res = adapter.restore_backup_entry(all_entries[2])
        self.assertIn("[✓] Restored 'app.py'", res)
        with open(os.path.join(self.proj_dir, "app.py"), "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "v1")

    def test_agent_core_line_of_time_interactive(self):
        backup_dir = os.path.join(self.proj_dir, ".agent_backups")
        os.makedirs(backup_dir, exist_ok=True)
        backup_adapter = FileBackupAdapter(backups_dir=backup_dir)

        for fname, content, mtime in [
            ("index.html_20261217_110000.bak", "<h1>Old v1</h1>", 1000.0),
            ("index.html_20261217_111000.bak", "<h1>Mid v2</h1>", 2000.0),
            ("index.html_20261217_112000.bak", "<h1>New v3</h1>", 3000.0),
        ]:
            p = os.path.join(backup_dir, fname)
            with open(p, "w", encoding="utf-8") as f:
                f.write(content)
            os.utime(p, (mtime, mtime))

        with open(os.path.join(self.proj_dir, "index.html"), "w", encoding="utf-8") as f:
            f.write("<h1>Current broken</h1>")

        proj_storage = JsonProjectStorageAdapter(storage_path=os.path.join(self.temp_dir.name, "projects.json"))
        proj_storage.register_project("TestProj", self.proj_dir)

        agent = AgentCore(
            llm=StubLLM(),
            storage=JsonSessionStorageAdapter(),
            backup=backup_adapter,
            ui=CLIUIAdapter(),
            plugins=PluginRegistry(),
            project_storage=proj_storage,
        )

        inputs = [
            "1",             # model
            "1",             # project
            "1",             # plan mode
            "/line_of_time", # open timeline
            "2",             # user chooses to see 2 backups (v3 and v2)
            "2",             # user selects #2 (v2) to recover
            "exit",
        ]
        with patch("builtins.input", side_effect=inputs):
            agent.start()

        with open(os.path.join(self.proj_dir, "index.html"), "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "<h1>Mid v2</h1>")


if __name__ == "__main__":
    unittest.main()
