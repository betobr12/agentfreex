import os
import tempfile
import unittest
from unittest.mock import patch
from agentfreex.adapters.search.duckduckgo_search_adapter import clean_html_to_text
from agentfreex.adapters.storage import FileBackupAdapter, JsonProjectStorageAdapter, JsonSessionStorageAdapter
from agentfreex.adapters.ui.cli_ui_adapter import CLIUIAdapter
from agentfreex.core.agent import AgentCore
from agentfreex.core.models import DevelopmentMode, Message, ToolCall
from agentfreex.core.ports.llm_port import LLMPort
from agentfreex.core.ports.search_port import SearchPort
from agentfreex.core.skills import ResearchToCodeSkill
from agentfreex.plugins.builtins import ModifyFilePlugin, ReadFilePlugin, WebSearchPlugin
from agentfreex.plugins.registry import PluginRegistry


class StubSearchPort(SearchPort):
    def __init__(self, hits_by_query=None, pages_by_url=None):
        self.hits_by_query = hits_by_query or {}
        self.pages_by_url = pages_by_url or {}
        self.queries_seen = []

    def search(self, query: str, max_results: int = 5):
        self.queries_seen.append(query)
        return self.hits_by_query.get(query, [])[:max_results]

    def fetch_page(self, url: str, max_chars: int = 1800) -> str:
        text = self.pages_by_url.get(url, "")
        return text[:max_chars] if text else ""


class ScriptedLLM(LLMPort):
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def list_models(self):
        return ["qwen2.5-coder:7b"]

    def chat(self, model, messages, tools):
        self.calls.append([dict(m) for m in messages])
        if self.responses:
            return self.responses.pop(0)
        return Message(role="assistant", content="Done."), []


class TestResearchToCodeSkill(unittest.TestCase):
    def setUp(self):
        self.orig_cwd = os.getcwd()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.proj_dir = os.path.join(self.temp_dir.name, "proj")
        os.makedirs(self.proj_dir, exist_ok=True)

    def tearDown(self):
        os.chdir(self.orig_cwd)
        self.temp_dir.cleanup()

    def test_clean_html_to_text_strips_noise_and_caps_length(self):
        raw_html = """
        <html>
          <head><style>body { color: black; }</style><script>alert('ad');</script></head>
          <body>
            <header>Site Header</header>
            <nav>Home | About | Contact</nav>
            <div class="sidebar-ads">Buy Now!</div>
            <main>
              <h1>Table Calculator Tutorial</h1>
              <p>Use JavaScript to evaluate cell formulas cleanly.</p>
            </main>
            <footer>Copyright 2026</footer>
          </body>
        </html>
        """
        cleaned = clean_html_to_text(raw_html, max_chars=200)
        self.assertIn("Table Calculator Tutorial", cleaned)
        self.assertIn("evaluate cell formulas cleanly", cleaned)
        self.assertNotIn("alert('ad')", cleaned)
        self.assertNotIn("Home | About", cleaned)
        self.assertNotIn("Buy Now!", cleaned)
        self.assertNotIn("Copyright 2026", cleaned)

        long_html = "<main><p>" + ("Word " * 600) + "</p></main>"
        capped = clean_html_to_text(long_html, max_chars=150)
        self.assertLessEqual(len(capped), 153)

    def test_five_step_skill_and_fallbacks(self):
        llm = ScriptedLLM([
            # Step 1: deconstruct
            (Message(role="assistant", content="- Features: editable grid, sum formulas\n- Edge Cases: circular refs"), []),
            # Step 2: generate 2-3 short queries
            (Message(role="assistant", content="1. html table calculator javascript\n2. spreadsheet cell formula js"), []),
            # Step 4: synthesize plan
            (Message(role="assistant", content="1. Create calc.html - build interactive table calculator"), []),
        ])
        search = StubSearchPort(
            hits_by_query={
                "html table calculator javascript": [
                    {"title": "MDN Table Guide", "href": "https://mdn.example/table", "body": "Table snippet"},
                    {"title": "Broken Page", "href": "https://broken.example/404", "body": "Fallback snippet text"},
                ],
                "spreadsheet cell formula js": [
                    {"title": "MDN Table Guide", "href": "https://mdn.example/table", "body": "Duplicate URL"},
                    {"title": "JS Formula Guide", "href": "https://js.example/formula", "body": "Formula snippet"},
                    {"title": "Extra 4th", "href": "https://extra.example/4", "body": "Should be capped at 3"},
                ],
            },
            pages_by_url={
                "https://mdn.example/table": "Clean MDN article about HTML tables.",
                "https://broken.example/404": "",  # simulates page load failure -> falls back to snippet
                "https://js.example/formula": "Clean JS formula evaluation guide.",
            },
        )
        skill = ResearchToCodeSkill(llm=llm, search=search, ui=CLIUIAdapter())
        result = skill.run("Build me a table calculator with formulas", "qwen2.5-coder:7b", self.proj_dir)

        self.assertEqual(result.queries, ["html table calculator javascript", "spreadsheet cell formula js"])
        self.assertEqual(len(result.sources), 3)
        self.assertEqual(result.sources[0]["content"], "Clean MDN article about HTML tables.")
        self.assertEqual(result.sources[1]["content"], "Fallback snippet text")
        self.assertIn("1. Create calc.html", result.plan)

        # Verify Title and URL metadata passed to Step 4 LLM call
        step4_user_msg = llm.calls[2][1]["content"]
        self.assertIn("MDN Table Guide", step4_user_msg)
        self.assertIn("https://mdn.example/table", step4_user_msg)

    def test_empty_search_retries_simpler_query_and_falls_back(self):
        llm = ScriptedLLM([
            (Message(role="assistant", content="- Logic: table calculator"), []),
            (Message(role="assistant", content="very obscure query"), []),
            (Message(role="assistant", content="1. Create table_calc.html - fallback plan"), []),
        ])
        search = StubSearchPort(hits_by_query={}, pages_by_url={})
        skill = ResearchToCodeSkill(llm=llm, search=search, ui=CLIUIAdapter())
        result = skill.run("Create a table calculator", "qwen2.5-coder:7b", self.proj_dir)

        # Should have tried the LLM query AND retried a simplified keyword query
        self.assertEqual(len(search.queries_seen), 2)
        self.assertEqual(result.sources, [])
        self.assertIn("1. Create table_calc.html", result.plan)

    def test_agent_core_research_command_end_to_end(self):
        os.chdir(self.proj_dir)
        proj_storage = JsonProjectStorageAdapter(storage_path=os.path.join(self.temp_dir.name, "projects.json"))
        proj_storage.register_project("TestProj", self.proj_dir)

        search = StubSearchPort(
            hits_by_query={
                "html table calculator": [
                    {"title": "Calc Guide", "href": "https://calc.example/guide", "body": "Calc snippet"}
                ]
            },
            pages_by_url={"https://calc.example/guide": "Use data-formula attributes on <td>."},
        )
        registry = PluginRegistry()
        registry.register_plugin(ReadFilePlugin())
        registry.register_plugin(ModifyFilePlugin(backup_adapter=FileBackupAdapter()))
        registry.register_plugin(WebSearchPlugin(search_adapter=search), enabled=False)

        llm = ScriptedLLM([
            # Step 1
            (Message(role="assistant", content="- Features: 2x2 table calculator"), []),
            # Step 2
            (Message(role="assistant", content="html table calculator"), []),
            # Step 4
            (Message(role="assistant", content="1. Create calc.html - table calculator UI and logic"), []),
            # Step 5: execute step 1 via modify_file
            (
                Message(
                    role="assistant",
                    content="",
                    tool_calls=[{
                        "function": {
                            "name": "modify_file",
                            "arguments": {"filepath": "calc.html", "content": "<table><tr><td>1+1=2</td></tr></table>\n"},
                        }
                    }],
                ),
                [ToolCall(name="modify_file", arguments={"filepath": "calc.html", "content": "<table><tr><td>1+1=2</td></tr></table>\n"})],
            ),
            (Message(role="assistant", content="Created calc.html."), []),
        ])

        agent = AgentCore(
            llm=llm,
            storage=JsonSessionStorageAdapter(),
            backup=FileBackupAdapter(),
            ui=CLIUIAdapter(),
            plugins=registry,
            project_storage=proj_storage,
            search=search,
        )

        inputs = [
            "1",                              # model
            "1",                              # project
            "1",                              # Plan mode
            "/research build table calculator",
            "1",                              # accept & execute in Auto mode
            "exit",
        ]
        with patch("builtins.input", side_effect=inputs):
            agent.start()

        self.assertTrue(os.path.exists(os.path.join(self.proj_dir, "calc.html")))


if __name__ == "__main__":
    unittest.main()
