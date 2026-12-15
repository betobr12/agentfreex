import os
import tempfile
import unittest
from unittest.mock import patch
from agentfreex.adapters.storage import FileBackupAdapter, JsonProjectStorageAdapter, JsonSessionStorageAdapter
from agentfreex.adapters.ui.cli_ui_adapter import CLIUIAdapter
from agentfreex.core.agent import AgentCore
from agentfreex.core.models import DevelopmentMode, Message, ToolCall
from agentfreex.core.parsers import extract_plan_steps
from agentfreex.core.ports.llm_port import LLMPort
from agentfreex.core.repo_map import build_project_tree
from agentfreex.plugins.builtins import ModifyFilePlugin, ReadFilePlugin
from agentfreex.plugins.registry import PluginRegistry


class ScriptedLLM(LLMPort):
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def list_models(self):
        return ["qwen2.5-coder:7b"]

    def chat(self, model, messages, tools):
        # Snapshot messages as seen by LLM
        self.calls.append([dict(m) for m in messages])
        if self.responses:
            return self.responses.pop(0)
        return Message(role="assistant", content="Done."), []


class TestLocalModelOptimizations(unittest.TestCase):
    def setUp(self):
        self.orig_cwd = os.getcwd()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.proj_dir = os.path.join(self.temp_dir.name, "proj")
        os.makedirs(self.proj_dir, exist_ok=True)

    def tearDown(self):
        os.chdir(self.orig_cwd)
        self.temp_dir.cleanup()

    def _make_agent(self, llm):
        proj_storage = JsonProjectStorageAdapter(
            storage_path=os.path.join(self.temp_dir.name, "projects.json")
        )
        proj_storage.register_project("TestProj", self.proj_dir)
        registry = PluginRegistry()
        registry.register_plugin(ReadFilePlugin())
        registry.register_plugin(ModifyFilePlugin(backup_adapter=FileBackupAdapter()))
        agent = AgentCore(
            llm=llm,
            storage=JsonSessionStorageAdapter(),
            backup=FileBackupAdapter(),
            ui=CLIUIAdapter(),
            plugins=registry,
            project_storage=proj_storage,
        )
        agent.model = "qwen2.5-coder:7b"
        agent.project_dir = self.proj_dir
        return agent

    def test_truncate_tool_output(self):
        short = "abc" * 100
        self.assertEqual(AgentCore._truncate_tool_output(short), short)

        long_text = ("A" * 1500) + ("B" * 1000) + ("C" * 1500)
        truncated = AgentCore._truncate_tool_output(long_text)
        self.assertTrue(truncated.startswith("A" * 1500))
        self.assertTrue(truncated.endswith("C" * 1500))
        self.assertIn("... [TRUNCATED: 1000 chars omitted] ...", truncated)

    def test_history_pruning_keeps_system_and_last_three_tools(self):
        agent = self._make_agent(ScriptedLLM([]))
        agent.messages = [
            {"role": "system", "content": "SYS"},
            {"role": "user", "content": "U1"},
            {"role": "tool", "content": "T1", "name": "read_file"},
            {"role": "tool", "content": "T2", "name": "read_file"},
            {"role": "tool", "content": "T3", "name": "read_file"},
            {"role": "tool", "content": "T4", "name": "read_file"},
            {"role": "tool", "content": "T5", "name": "read_file"},
        ]
        pruned = agent._get_pruned_messages()
        self.assertEqual(pruned[0]["content"], "SYS")
        self.assertEqual(pruned[2]["content"], "[Previous tool output omitted to save context window]")
        self.assertEqual(pruned[3]["content"], "[Previous tool output omitted to save context window]")
        self.assertEqual(pruned[4]["content"], "T3")
        self.assertEqual(pruned[5]["content"], "T4")
        self.assertEqual(pruned[6]["content"], "T5")
        # Original messages must remain untouched for session storage
        self.assertEqual(agent.messages[2]["content"], "T1")

    def test_process_turn_truncates_and_uses_pruned_messages(self):
        big_file = os.path.join(self.proj_dir, "big.txt")
        with open(big_file, "w", encoding="utf-8") as f:
            f.write("X" * 4000)

        llm = ScriptedLLM([
            (
                Message(
                    role="assistant",
                    content="",
                    tool_calls=[{"function": {"name": "read_file", "arguments": {"filepath": big_file}}}],
                ),
                [ToolCall(name="read_file", arguments={"filepath": big_file})],
            ),
            (Message(role="assistant", content="Read complete."), []),
        ])
        agent = self._make_agent(llm)
        agent.mode = DevelopmentMode.PLAN
        agent.messages = [
            {"role": "system", "content": "SYS"},
            {"role": "tool", "content": "OLD1", "name": "read_file"},
            {"role": "tool", "content": "OLD2", "name": "read_file"},
            {"role": "tool", "content": "OLD3", "name": "read_file"},
            {"role": "user", "content": "Read big.txt"},
        ]
        agent.process_turn()

        # First LLM call had 3 tool messages, all kept
        self.assertEqual(llm.calls[0][1]["content"], "OLD1")
        # Second LLM call had 4 tool messages, so OLD1 was pruned
        self.assertEqual(llm.calls[1][1]["content"], "[Previous tool output omitted to save context window]")
        # Newly appended tool result in agent.messages should be truncated
        tool_msgs = [m for m in agent.messages if m.get("role") == "tool"]
        self.assertIn("... [TRUNCATED: 1000 chars omitted] ...", tool_msgs[-1]["content"])

    def test_markdown_safety_net_avoids_orphan_tool_role(self):
        os.chdir(self.proj_dir)
        llm = ScriptedLLM([
            (
                Message(
                    role="assistant",
                    content="Here is `hello.py`:\n```python\nprint('hello world')\n```\n",
                ),
                [],
            )
        ])
        agent = self._make_agent(llm)
        agent.mode = DevelopmentMode.AUTO
        agent.messages = [
            {"role": "system", "content": "SYS"},
            {"role": "user", "content": "Create hello.py"},
        ]
        agent.process_turn()

        self.assertTrue(os.path.exists(os.path.join(self.proj_dir, "hello.py")))
        self.assertFalse(any(m.get("role") == "tool" for m in agent.messages))
        self.assertTrue(
            any(
                m.get("role") == "user" and "[SYSTEM NOTICE]: Auto-extracted and wrote 'hello.py'" in m.get("content", "")
                for m in agent.messages
            )
        )

    def test_build_project_tree_ignores_noise_and_respects_limits(self):
        # Create noisy dirs and valid nested structure
        for noisy in [".git", "node_modules", "__pycache__", ".venv", "dist", "build"]:
            os.makedirs(os.path.join(self.proj_dir, noisy), exist_ok=True)
            with open(os.path.join(self.proj_dir, noisy, "ignored.txt"), "w", encoding="utf-8") as f:
                f.write("noise")

        deep = os.path.join(self.proj_dir, "src", "a", "b", "c")
        os.makedirs(deep, exist_ok=True)
        with open(os.path.join(deep, "too_deep.py"), "w", encoding="utf-8") as f:
            f.write("pass")
        with open(os.path.join(self.proj_dir, "src", "main.py"), "w", encoding="utf-8") as f:
            f.write("pass")

        tree = build_project_tree(self.proj_dir, max_depth=3, max_entries=60)
        self.assertNotIn("node_modules", tree)
        self.assertNotIn(".git", tree)
        self.assertNotIn("__pycache__", tree)
        self.assertIn("src/", tree)
        self.assertIn("main.py", tree)
        self.assertNotIn("too_deep.py", tree)

        # Max entries truncation
        many_dir = os.path.join(self.temp_dir.name, "many")
        os.makedirs(many_dir, exist_ok=True)
        for i in range(70):
            with open(os.path.join(many_dir, f"file_{i:02d}.txt"), "w", encoding="utf-8") as f:
                f.write("x")
        many_tree = build_project_tree(many_dir, max_depth=3, max_entries=60)
        self.assertIn("... (more files omitted)", many_tree)

        # Prompt injection
        agent = self._make_agent(ScriptedLLM([]))
        plan_prompt = agent.get_system_prompt(DevelopmentMode.PLAN, self.proj_dir)
        auto_prompt = agent.get_system_prompt(DevelopmentMode.AUTO, self.proj_dir)
        self.assertIn("PROJECT STRUCTURE:\n", plan_prompt)
        self.assertIn("src/", plan_prompt)
        self.assertIn("PROJECT STRUCTURE:\n", auto_prompt)
        self.assertIn("main.py", auto_prompt)

    def test_extract_plan_steps_and_step_by_step_execution(self):
        plan_md = (
            "Here is the plan:\n"
            "1. Create app.py - main entrypoint\n"
            "2. Create utils.py - helper functions\n"
            "```python\n"
            "1. Not a step inside code block\n"
            "```\n"
            "    1. Nested sub-item ignored\n"
            "**3.** Add tests - unit tests\n"
        )
        steps = extract_plan_steps(plan_md)
        self.assertEqual(
            steps,
            [
                "1. Create app.py - main entrypoint",
                "2. Create utils.py - helper functions",
                "3. Add tests - unit tests",
            ],
        )

        llm = ScriptedLLM([
            (Message(role="assistant", content="1. Create one.py - first\n2. Create two.py - second"), []),
            (Message(role="assistant", content="Step 1 done."), []),
            (Message(role="assistant", content="Step 2 done."), []),
        ])
        agent = self._make_agent(llm)

        inputs = [
            "1",              # model
            "1",              # project selection
            "1",              # Plan mode
            "Build two files",# user request
            "1",              # accept & execute in Auto Mode
            "exit",           # exit
        ]
        with patch("builtins.input", side_effect=inputs):
            agent.start()

        # Verify 1 plan call + 2 step-by-step execution calls = 3 LLM calls
        self.assertEqual(len(llm.calls), 3)
        user_contents = [m["content"] for m in agent.messages if m.get("role") == "user"]
        self.assertTrue(any("Execute ONLY Step 1 of 2" in c for c in user_contents))
        self.assertTrue(any("Execute ONLY Step 2 of 2" in c for c in user_contents))

    def test_internet_on_updates_project_without_orphan_tool_or_system(self):
        from agentfreex.core.ports.search_port import SearchPort
        from agentfreex.plugins.builtins import WebSearchPlugin

        class StubSearch(SearchPort):
            def search(self, query: str, max_results: int = 5):
                return [{"title": "Doc", "href": "https://example.com", "body": "Example snippet"}]

        os.chdir(self.proj_dir)
        llm = ScriptedLLM([
            # Turn 1: text-JSON fallback tool call (tool_calls=None on Message)
            (
                Message(role="assistant", content='{"name": "web_search", "arguments": {"query": "flask app"}}', tool_calls=None),
                [ToolCall(name="web_search", arguments={"query": "flask app"})],
            ),
            # Turn 2: creates file via modify_file
            (
                Message(
                    role="assistant",
                    content="",
                    tool_calls=[{"function": {"name": "modify_file", "arguments": {"filepath": "app.py", "content": "print('ok')\n"}}}],
                ),
                [ToolCall(name="modify_file", arguments={"filepath": "app.py", "content": "print('ok')\n"})],
            ),
            (Message(role="assistant", content="Created app.py."), []),
        ])
        agent = self._make_agent(llm)
        agent.plugins.register_plugin(WebSearchPlugin(search_adapter=StubSearch()), enabled=False)
        agent.mode = DevelopmentMode.AUTO
        agent.messages = [{"role": "system", "content": agent.get_system_prompt(agent.mode, self.proj_dir)}]
        agent.set_internet_enabled(True)

        # No mid-conversation role:"system" messages
        system_indices = [i for i, m in enumerate(agent.messages) if m.get("role") == "system"]
        self.assertEqual(system_indices, [0])

        agent.messages.append({"role": "user", "content": "Create app.py"})
        agent.process_turn()

        # File must be created on disk
        self.assertTrue(os.path.exists(os.path.join(self.proj_dir, "app.py")))
        # Turn 1 had no native tool_calls, so its result must be role:"user", not an orphan role:"tool"
        self.assertTrue(
            any(m.get("role") == "user" and "[TOOL RESULT (web_search)]" in m.get("content", "") for m in agent.messages)
        )

    def test_markdown_extraction_headings_comments_and_param_aliases(self):
        from agentfreex.core.parsers import extract_files_from_markdown

        md = (
            "### app.py\n"
            "```python\nprint('from heading')\n```\n\n"
            "**style.css**\n"
            "```css\nbody { color: red; }\n```\n\n"
            "```html\n<!-- index.html -->\n<h1>Hi</h1>\n```\n"
        )
        extracted = extract_files_from_markdown(md)
        paths = [p for p, _ in extracted]
        self.assertEqual(paths, ["app.py", "style.css", "index.html"])

        os.chdir(self.proj_dir)
        mod = ModifyFilePlugin()
        res = mod.execute({"path": "alias_test.txt", "content": "hello"})
        self.assertTrue(res.success)
        reader = ReadFilePlugin()
        read_res = reader.execute({"file_path": "alias_test.txt"})
        self.assertTrue(read_res.success)
        self.assertEqual(read_res.content, "hello")

    def test_extract_tool_calls_with_nested_braces_and_literal_newlines(self):
        from agentfreex.core.parsers import extract_tool_calls_from_text

        # Nested CSS/JS braces + literal newlines inside content string
        raw_text = (
            "<tool_call>\n"
            '{"name": "modify_file", "arguments": {"filepath": "index.html", "content": "<html>\n'
            '<style>body { color: red; .box { margin: 0; } }</style>\n'
            '<body><h1>Hi</h1></body>\n</html>"}}\n'
            "</tool_call>"
        )
        calls = extract_tool_calls_from_text(raw_text)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].name, "modify_file")
        self.assertEqual(calls[0].arguments["filepath"], "index.html")
        self.assertIn("body { color: red;", calls[0].arguments["content"])

        # OpenAI function wrapper with stringified arguments
        wrapped = '{"type": "function", "function": {"name": "modify_file", "arguments": "{\\"filepath\\": \\"a.py\\", \\"content\\": \\"x = {1: 2}\\"}"}}'
        calls2 = extract_tool_calls_from_text(wrapped)
        self.assertEqual(len(calls2), 1)
        self.assertEqual(calls2[0].arguments["filepath"], "a.py")
        self.assertEqual(calls2[0].arguments["content"], "x = {1: 2}")

    def test_extract_files_from_fence_header_and_legacy_session_sanitization(self):
        from agentfreex.core.parsers import extract_files_from_markdown

        md = "```python:utils/calc.py\ndef add(a, b):\n    return a + b\n```\n"
        extracted = extract_files_from_markdown(md)
        self.assertEqual(len(extracted), 1)
        self.assertEqual(extracted[0][0], "utils/calc.py")

        agent = self._make_agent(ScriptedLLM([]))
        agent.messages = [
            {"role": "system", "content": "SYS0"},
            {"role": "system", "content": "MID_SYS"},
            {"role": "assistant", "content": "No tool calls here"},
            {"role": "tool", "content": "ORPHAN_TOOL", "name": "modify_file"},
        ]
        pruned = agent._get_pruned_messages()
        self.assertEqual(pruned[0]["role"], "system")
        self.assertEqual(pruned[1]["role"], "user")
        self.assertEqual(pruned[3]["role"], "user")
        self.assertNotIn("name", pruned[3])

    def test_markdown_natural_language_closest_match_and_auto_nudge(self):
        from agentfreex.core.parsers import extract_files_from_markdown

        md = (
            "We already checked calculator.html. Aqui está o arquivo calculator.php:\n"
            "```php\n<?php echo 1+1; ?>\n```\n\n"
            "Here is the updated /index.html:\n"
            "```html\n<h1>Calc</h1>\n```\n\n"
            "To run with package.json, execute:\n"
            "```bash\nnpm start\n```\n"
        )
        extracted = extract_files_from_markdown(md)
        paths = [p for p, _ in extracted]
        self.assertEqual(paths, ["calculator.php", "/index.html"])

        # Test leading slash normalization writes inside project_dir
        os.chdir(self.proj_dir)
        agent = self._make_agent(ScriptedLLM([]))
        agent.mode = DevelopmentMode.AUTO
        written = agent._apply_markdown_safety_net(md)
        self.assertEqual(written, 2)
        self.assertTrue(os.path.exists(os.path.join(self.proj_dir, "calculator.php")))
        self.assertTrue(os.path.exists(os.path.join(self.proj_dir, "index.html")))

        # Test auto-nudge when model prints raw code without ANY filename
        llm = ScriptedLLM([
            (Message(role="assistant", content="Here is the code:\n```python\nprint('hi')\n```\n"), []),
            (
                Message(
                    role="assistant",
                    content="",
                    tool_calls=[{"function": {"name": "modify_file", "arguments": {"filepath": "nudged.py", "content": "print('hi')\n"}}}],
                ),
                [ToolCall(name="modify_file", arguments={"filepath": "nudged.py", "content": "print('hi')\n"})],
            ),
            (Message(role="assistant", content="Saved nudged.py."), []),
        ])
        agent2 = self._make_agent(llm)
        agent2.mode = DevelopmentMode.AUTO
        agent2.messages = [
            {"role": "system", "content": "SYS"},
            {"role": "user", "content": "Write a python script"},
        ]
        agent2.process_turn()
        self.assertTrue(os.path.exists(os.path.join(self.proj_dir, "nudged.py")))
        self.assertEqual(len(llm.calls), 3)


if __name__ == "__main__":
    unittest.main()
