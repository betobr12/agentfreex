"""Core Domain Agent implementing the Hexagonal Architecture orchestrator."""

import datetime
import os
from typing import Any, Dict, List, Optional
from agentfreex.core.models import DevelopmentMode, Message, SessionMetadata, ToolCall
from agentfreex.core.parsers import extract_files_from_markdown, extract_plan_steps, has_code_blocks
from agentfreex.core.ports.llm_port import LLMPort
from agentfreex.core.ports.search_port import SearchPort
from agentfreex.core.ports.storage_port import BackupPort, ProjectStoragePort, SessionStoragePort
from agentfreex.core.ports.ui_port import UIPort
from agentfreex.core.repo_map import build_project_tree
from agentfreex.core.safety import NEVER_EXECUTE_RULES
from agentfreex.core.skills import ResearchToCodeSkill
from agentfreex.plugins.registry import PluginRegistry


class AgentCore:
    """Domain Core Engine for AgentFreeX."""

    def __init__(
        self,
        llm: LLMPort,
        storage: SessionStoragePort,
        backup: BackupPort,
        ui: UIPort,
        plugins: PluginRegistry,
        project_storage: ProjectStoragePort,
        search: Optional[SearchPort] = None,
    ):
        self.llm = llm
        self.storage = storage
        self.backup = backup
        self.ui = ui
        self.plugins = plugins
        self.project_storage = project_storage
        if search is not None:
            self.search: Optional[SearchPort] = search
        else:
            web_plugin = plugins.get_plugin("web_search")
            self.search = getattr(web_plugin, "search_adapter", None) if web_plugin else None

        self.model: str = ""
        self.mode: DevelopmentMode = DevelopmentMode.PLAN
        self.project_dir: str = "."
        self.session_id: str = ""
        self.messages: List[Dict[str, Any]] = []
        self.last_plan: str = ""
        self.internet_enabled: bool = False

    def get_system_prompt(self, mode: DevelopmentMode, project_dir: str) -> str:
        """Return strict system prompt tailored to the selected mode, project directory, and internet status."""
        dir_info = f" The target project root is '{project_dir}'." if project_dir else ""
        project_tree = build_project_tree(project_dir) if project_dir else "(unknown)"
        project_structure_section = f"\n\nPROJECT STRUCTURE:\n{project_tree}"

        internet_tool_info = (
            "\n7. You have access to the `web_search` tool (powered by DuckDuckGo). "
            "Only use `web_search` when you need external documentation, library syntax, or error solutions; "
            "after searching, you MUST still invoke `modify_file` to create or update the project files on disk."
            if self.internet_enabled
            else ""
        )
        if mode == DevelopmentMode.PLAN:
            plan_net = (
                " You may also use `web_search` to research online documentation and architectural patterns via DuckDuckGo."
                if self.internet_enabled
                else ""
            )
            return (
                "You are a software architect. You may read files and run read-only commands "
                f"(like ls, cat, git status) to understand the project.{dir_info}{plan_net} You are STRICTLY FORBIDDEN "
                "from modifying files or running destructive commands. Your goal is to explore "
                "and output a clear, numbered list of concrete steps (e.g., `1. Create/modify <file> - <short description>`)."
                f"{project_structure_section}"
            )
        return (
            "You are an expert local AI developer agent running on Pop!_OS (Linux). "
            f"You can read files, modify files, and execute terminal commands.{dir_info}\n"
            "CRITICAL TOOL INSTRUCTIONS:\n"
            "1. When creating, modifying, or writing files, you MUST invoke the `modify_file` tool. "
            "Do NOT just print markdown code blocks or tell the user to create files. You must create them on disk.\n"
            "2. When modifying an existing file: Always provide the COMPLETE, FULL file content. "
            "NEVER output placeholders like '...' or '// rest of code' or '<html>...</html>' because `modify_file` replaces the entire file.\n"
            "3. Always use `read_file` first to inspect the existing code before making modifications.\n"
            "4. When running commands, call `execute_command`.\n"
            "5. NEVER EXECUTE destructive OS, Git, or SQL commands (e.g., `rm -rf /`, `rm -rf ~`, `mkfs`, `dd` to `/dev/*`, fork bombs, `shutdown`/`reboot`, `chmod -R 777 /`, `curl ... | bash`, `iptables -F`, `git push --force`, `git reset --hard`, `git clean -fd`, `rm -rf .git`, `DROP DATABASE`, `DROP TABLE`, `TRUNCATE TABLE`, `DELETE`/`UPDATE` without `WHERE`).\n"
            f"6. Plan logically, handle errors gracefully, and explain your changes clearly.{internet_tool_info}"
            f"{project_structure_section}"
        )

    def _refresh_system_prompt(self) -> None:
        """Ensure index 0 has the latest system prompt for the active mode and project."""
        fresh_prompt = self.get_system_prompt(self.mode, self.project_dir)
        if self.messages and isinstance(self.messages[0], dict) and self.messages[0].get("role") == "system":
            self.messages[0]["content"] = fresh_prompt
        else:
            self.messages.insert(0, {"role": "system", "content": fresh_prompt})

    def set_internet_enabled(self, enabled: bool, notify: bool = True) -> None:
        """Toggle DuckDuckGo internet search and update LLM prompt and tools."""
        self.internet_enabled = enabled
        self.plugins.set_plugin_enabled("web_search", enabled)
        self._refresh_system_prompt()

        if notify:
            status_str = "ENABLED" if enabled else "DISABLED"
            detail = (
                "You can now call the `web_search` tool to search DuckDuckGo for live documentation, answers, and libraries."
                if enabled
                else "The `web_search` tool is now disabled."
            )
            self.messages.append({
                "role": "user",
                "content": f"[SYSTEM NOTIFICATION]: DuckDuckGo Internet Search has been {status_str} by the user. {detail}",
            })
        self.save_state()

    def _update_system_prompt(self, new_mode: DevelopmentMode) -> None:
        """Update system prompt and add instruction for the LLM upon mode change."""
        self.mode = new_mode
        new_system_prompt = self.get_system_prompt(new_mode, self.project_dir)

        if self.messages and isinstance(self.messages[0], dict) and self.messages[0].get("role") == "system":
            self.messages[0]["content"] = new_system_prompt

        mode_desc = (
            "Accept Mode. You can now propose file modifications and commands, but the user must approve each one before execution."
            if new_mode == DevelopmentMode.ACCEPT
            else "Auto Mode. You can now execute file modifications and commands autonomously to fulfill the task."
            if new_mode == DevelopmentMode.AUTO
            else "Plan Mode. Write operations are blocked; focus on research and planning."
        )
        self.messages.append({
            "role": "user",
            "content": f"[SYSTEM NOTIFICATION]: The user switched mode to {new_mode.value.upper()} ({mode_desc}). Proceed accordingly."
        })

    def save_state(self) -> None:
        """Persist current session state to storage."""
        self.storage.save_session(
            session_id=self.session_id,
            messages=self.messages,
            mode=self.mode,
            model=self.model,
            project_dir=self.project_dir,
            internet_enabled=self.internet_enabled,
        )

    @staticmethod
    def _truncate_tool_output(
        content: str,
        max_chars: int = 3500,
        head_chars: int = 1500,
        tail_chars: int = 1500,
    ) -> str:
        """Truncate overly long tool outputs while keeping head and tail context."""
        if not content or len(content) <= max_chars:
            return content
        omitted_chars = len(content) - (head_chars + tail_chars)
        return (
            f"{content[:head_chars]}"
            f"\n... [TRUNCATED: {omitted_chars} chars omitted] ...\n"
            f"{content[-tail_chars:]}"
        )

    def _get_pruned_messages(self) -> List[Dict[str, Any]]:
        """Return a pruned and sanitized copy of messages for LLM calls.

        Preserves index 0 (system prompt), keeps the last 3 tool outputs in full, replaces
        older tool outputs with a compact placeholder, and converts any legacy mid-conversation
        system messages or orphan tool messages to role 'user' so chat templates never break.
        """
        if not self.messages:
            return []

        tool_indices = [
            idx for idx, msg in enumerate(self.messages)
            if idx != 0 and isinstance(msg, dict) and msg.get("role") == "tool"
        ]
        keep_tool_indices = set(tool_indices[-3:])

        pruned: List[Dict[str, Any]] = []
        expecting_tool = False

        for idx, msg in enumerate(self.messages):
            if idx == 0:
                pruned.append(msg)
                continue

            if not isinstance(msg, dict):
                pruned.append(msg)
                expecting_tool = False
                continue

            role = msg.get("role")
            if role == "assistant":
                expecting_tool = bool(msg.get("tool_calls"))
                pruned.append(msg)
            elif role == "tool":
                pruned_msg = dict(msg)
                if idx not in keep_tool_indices:
                    pruned_msg["content"] = "[Previous tool output omitted to save context window]"
                if not expecting_tool:
                    # Convert orphan tool message (from legacy sessions) to user role
                    pruned_msg["role"] = "user"
                    pruned_msg.pop("name", None)
                pruned.append(pruned_msg)
            elif role == "system":
                # Avoid mid-conversation system roles breaking local LLM templates
                pruned_msg = dict(msg)
                pruned_msg["role"] = "user"
                pruned.append(pruned_msg)
                expecting_tool = False
            else:
                pruned.append(msg)
                expecting_tool = False
        return pruned

    def _execute_direct_search(self, query: str) -> None:
        """Directly query DuckDuckGo, display results, and process with assistant."""
        self.ui.render_message(f"Searching DuckDuckGo for: '{query}'...", level="auto")
        plugin = self.plugins.get_plugin("web_search")
        if not plugin:
            self.ui.render_message("Web search plugin not found.", level="error")
            return

        res = plugin.execute({"query": query, "max_results": 5})
        self.ui.render_tool_output(f"web_search -> '{query}'", res.content)

        truncated_results = self._truncate_tool_output(res.content)
        action_hint = (
            " If the request involves creating or modifying project files, invoke `modify_file` to write them to disk."
            if self.mode in [DevelopmentMode.AUTO, DevelopmentMode.ACCEPT]
            else ""
        )
        prompt = (
            f"Here are the live DuckDuckGo web search results for '{query}':\n\n"
            f"{truncated_results}\n\n"
            f"Please analyze these live search results to understand and answer the request thoroughly.{action_hint}"
        )
        self.messages.append({"role": "user", "content": prompt})
        self.process_turn()
        self.save_state()

    def _apply_markdown_safety_net(self, content: str) -> int:
        """Parse and write markdown file code blocks when in AUTO or ACCEPT mode.

        Returns the number of files detected and dispatched.
        """
        if self.mode not in [DevelopmentMode.AUTO, DevelopmentMode.ACCEPT] or not content:
            return 0

        detected_files = extract_files_from_markdown(content)
        if not detected_files:
            return 0

        self.ui.render_message(
            f"Auto-detected {len(detected_files)} project file(s) in response. Writing to disk...",
            level="auto",
        )
        abs_proj = os.path.abspath(self.project_dir) if self.project_dir else ""
        for fpath, fcontent in detected_files:
            # Guard against models outputting leading '/' for project-relative paths (e.g., '/index.html')
            if fpath.startswith("/") and abs_proj and not os.path.abspath(fpath).startswith(abs_proj):
                fpath = fpath.lstrip("/")
            fake_tc = ToolCall(
                name="modify_file",
                arguments={"filepath": fpath, "content": fcontent},
            )
            res_content = self.plugins.dispatch(fake_tc, self.mode, self.ui)
            self.ui.render_tool_output(f"modify_file -> {fpath}", res_content)
            truncated_res = self._truncate_tool_output(res_content)
            self.messages.append({
                "role": "user",
                "content": f"[SYSTEM NOTICE]: Auto-extracted and wrote '{fpath}' to disk. Result: {truncated_res}",
            })
        return len(detected_files)

    def process_turn(self, max_iterations: int = 10) -> None:
        """Run an iterative agent turn with tool execution."""
        if self.project_dir and os.path.isdir(self.project_dir):
            try:
                if os.path.abspath(os.getcwd()) != os.path.abspath(self.project_dir):
                    os.chdir(self.project_dir)
            except OSError:
                pass

        callable_tools = self.plugins.get_callable_tools()
        nudged_for_write = False

        for _ in range(max_iterations):
            try:
                assistant_msg, tool_calls = self.llm.chat(
                    model=self.model,
                    messages=self._get_pruned_messages(),
                    tools=callable_tools,
                )
            except Exception as e:
                self.ui.render_message(f"Error calling LLM: {e}", level="error")
                break

            if tool_calls:
                self.messages.append(assistant_msg.to_dict())
                has_native_tool_calls = bool(assistant_msg.tool_calls)

                for tc in tool_calls:
                    result_content = self.plugins.dispatch(tc, self.mode, self.ui)
                    self.ui.render_tool_output(tc.name, result_content)
                    truncated_result = self._truncate_tool_output(result_content)
                    if has_native_tool_calls:
                        self.messages.append({
                            "role": "tool",
                            "content": truncated_result,
                            "name": tc.name,
                        })
                    else:
                        # Avoid orphan role:"tool" when tool call came from text-JSON fallback
                        self.messages.append({
                            "role": "user",
                            "content": (
                                f"[TOOL RESULT ({tc.name})]:\n{truncated_result}\n\n"
                                "Proceed with completing the task (call `modify_file` to create or update project files on disk if needed)."
                            ),
                        })

                if not any(tc.name == "modify_file" for tc in tool_calls):
                    self._apply_markdown_safety_net(assistant_msg.content)
            else:
                self.ui.render_assistant_response(assistant_msg.content)
                self.messages.append(assistant_msg.to_dict())
                written_count = self._apply_markdown_safety_net(assistant_msg.content)

                # If model printed raw code without any filename in AUTO/ACCEPT mode,
                # nudge it once to invoke modify_file so files actually get created on disk.
                if (
                    written_count == 0
                    and not nudged_for_write
                    and self.mode in [DevelopmentMode.AUTO, DevelopmentMode.ACCEPT]
                    and has_code_blocks(assistant_msg.content)
                ):
                    nudged_for_write = True
                    self.ui.render_message(
                        "Code printed in chat without saving to disk. Requesting model to call modify_file...",
                        level="auto",
                    )
                    self.messages.append({
                        "role": "user",
                        "content": (
                            "[SYSTEM NOTICE]: You printed code in chat instead of saving it to disk. "
                            "You MUST call the `modify_file` tool right now with the exact `filepath` and complete `content` "
                            "to create or update the file(s) in the project folder."
                        ),
                    })
                    continue
                break

    def _execute_approved_plan(self, plan_text: str, research_context: str = "") -> None:
        """Execute an approved plan step by step, falling back to single-turn if unnumbered."""
        steps = extract_plan_steps(plan_text)
        context_block = f"\n\n### RESEARCH CONTEXT:\n{research_context}\n" if research_context else ""

        if steps:
            total_steps = len(steps)
            for idx, step in enumerate(steps, start=1):
                self.ui.render_message(
                    f"Executing step {idx}/{total_steps}: {step}",
                    level="auto",
                )
                step_instruction = (
                    f"Execute ONLY Step {idx} of {total_steps} from the approved plan:\n"
                    f"STEP: {step}{context_block}\n\n"
                    "INSTRUCTIONS:\n"
                    "1. Focus strictly on completing this single step now.\n"
                    "2. Write complete, clean, working code using `modify_file` (or `execute_command` if needed).\n"
                    "3. Do NOT jump ahead to later steps."
                )
                self.messages.append({"role": "user", "content": step_instruction})
                self.process_turn()
                self.save_state()
        else:
            auto_instruction = (
                "The plan below has been approved. Execute this exact plan now.\n\n"
                f"### APPROVED PLAN:\n{plan_text}{context_block}\n\n"
                "INSTRUCTIONS:\n"
                "1. Call `modify_file` for each file specified in the approved plan to write them to disk.\n"
                "2. Do NOT change the plan or switch technologies.\n"
                "3. Begin creating the files immediately."
            )
            self.messages.append({"role": "user", "content": auto_instruction})
            self.process_turn()
            self.save_state()

    def start(self) -> None:
        """Run the interactive boot sequence and main chat loop."""
        self.ui.render_banner()

        # 1. Select model
        try:
            available_models = self.llm.list_models()
        except Exception as e:
            self.ui.render_message(str(e), level="error")
            return

        if not available_models:
            self.ui.render_message("No local models found in Ollama runtime.", level="error")
            return

        self.model = self.ui.prompt_model(available_models)

        # 2. Select / Register target project directory
        registered_projects = self.project_storage.list_projects()
        alias, project_dir = self.ui.prompt_project_selection(registered_projects)
        self.project_storage.register_project(alias, project_dir)
        self.project_dir = project_dir
        try:
            os.chdir(project_dir)
        except Exception as e:
            self.ui.render_message(f"Could not change directory to '{project_dir}': {e}", level="error")

        # 3. Session discovery
        existing_sessions = self.storage.list_sessions(self.project_dir)
        selected_session = None
        if existing_sessions:
            selected_session = self.ui.prompt_session_choice(existing_sessions)

        if selected_session:
            self.session_id = selected_session.id
            msgs, mode, model_loaded, net_loaded = self.storage.load_session(self.session_id, self.project_dir)
            self.messages = msgs
            self.mode = mode
            if model_loaded:
                self.model = model_loaded
            self.set_internet_enabled(net_loaded, notify=False)
            self.ui.render_message(
                f"Loaded session '{self.session_id}' in {self.mode.value.upper()} mode ({len(self.messages)} messages).",
                level="success",
            )
        else:
            self.mode = self.ui.prompt_mode()
            self.session_id = f"session_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"
            self.messages = [{"role": "system", "content": self.get_system_prompt(self.mode, self.project_dir)}]

        self.save_state()

        # Ready Header
        print("\n" + "=" * 50)
        print(f" AGENT READY")
        print(f" • Model:    {self.model}")
        print(f" • Mode:     {self.mode.value.upper()}")
        print(f" • Session:  {self.session_id}")
        print(f" • Project:  {self.project_dir}")
        print(f" • Internet: {'ENABLED (DuckDuckGo)' if self.internet_enabled else 'DISABLED'}")
        print(" Type '/help' for commands or 'exit' to quit.")
        print("=" * 50)

        # Main Chat Loop
        while True:
            user_input = self.ui.prompt_user_input(self.internet_enabled, self.mode)
            if not user_input:
                continue

            # Command: exit / quit
            if user_input.lower() in ["exit", "quit"]:
                print("\nExiting session. Goodbye!")
                break

            # Command: /help
            if user_input.lower() in ["/help", "help"]:
                self.ui.render_help(self.model, self.mode, self.project_dir, self.session_id, self.internet_enabled)
                continue

            # Command: /enable_internet [optional query]
            if user_input.lower().startswith("/enable_internet") or user_input.lower().startswith("enable_internet"):
                parts = user_input.split(maxsplit=1)
                query = parts[1].strip() if len(parts) > 1 else ""
                self.set_internet_enabled(True)
                print("\n" + "=" * 55)
                print("       🌐 DUCKDUCKGO INTERNET SEARCH ENABLED         ")
                print("=" * 55)
                print(" • Status: LIVE INTERNET ACCESS IS NOW ACTIVE")
                print(" • Prompt updated to: [User | 🌐 Internet ON]:")
                print(" • The agent will now query DuckDuckGo to understand requests.")
                print(" • Direct search command: /seek <query>")
                print("=" * 55)
                if query:
                    self._execute_direct_search(query)
                continue

            # Command: /disable_internet
            if user_input.lower() in ["/disable_internet", "disable_internet"]:
                self.set_internet_enabled(False)
                print("\n" + "=" * 55)
                print("       🚫 DUCKDUCKGO INTERNET SEARCH DISABLED        ")
                print("=" * 55)
                print(" • Status: OFFLINE MODE (Local files and memory only)")
                print(" • Prompt reverted to: [User]:")
                print("=" * 55)
                continue

            # Command: /seek or /search
            if (
                user_input.lower() in ["/seek", "/search", "seek"]
                or user_input.lower().startswith("/seek ")
                or user_input.lower().startswith("/search ")
            ):
                parts = user_input.split(maxsplit=1)
                query = parts[1].strip() if len(parts) > 1 else ""
                if not query:
                    try:
                        query = input("Enter search query (or press Enter to cancel): ").strip()
                    except (KeyboardInterrupt, EOFError):
                        continue
                    if not query:
                        continue
                if not self.internet_enabled:
                    self.set_internet_enabled(True)
                    self.ui.render_message("Auto-enabled DuckDuckGo internet search.", level="success")
                self._execute_direct_search(query)
                continue

            # Command: /internet
            if user_input.lower() in ["/internet", "internet"]:
                new_state = not self.internet_enabled
                self.set_internet_enabled(new_state)
                status_word = "ENABLED" if new_state else "DISABLED"
                level = "success" if new_state else "info"
                self.ui.render_message(f"DuckDuckGo Internet Search {status_word}.", level=level)
                continue

            # Command: /models
            if user_input.lower() in ["/models", "models"]:
                try:
                    available = self.llm.list_models()
                except Exception as e:
                    self.ui.render_message(f"Error fetching models: {e}", level="error")
                    continue

                if not available:
                    self.ui.render_message("No local models found in Ollama runtime.", level="error")
                    continue

                new_model = self.ui.prompt_model_switch(available, self.model)
                if new_model != self.model:
                    self.model = new_model
                    self.save_state()
                    self.ui.render_message(f"Active model switched to: {self.model}", level="success")
                continue

            # Command: /projects
            if user_input.lower() in ["/projects", "projects"]:
                registered = self.project_storage.list_projects()
                action, payload = self.ui.prompt_project_management(registered, self.project_dir)
                if action == "switch" and payload:
                    new_proj = payload
                    self.project_dir = new_proj.path
                    try:
                        os.chdir(new_proj.path)
                    except Exception as e:
                        self.ui.render_message(f"Could not switch directory to {new_proj.path}: {e}", level="error")
                    self.ui.render_message(
                        f"Switched active project to '{new_proj.name}' ({new_proj.path})",
                        level="success",
                    )
                    # Check for sessions in new project
                    available = self.storage.list_sessions(self.project_dir)
                    chosen = None
                    if available:
                        chosen = self.ui.prompt_session_choice(available)
                    if chosen:
                        self.session_id = chosen.id
                        msgs, mode, model_loaded, net_loaded = self.storage.load_session(self.session_id, self.project_dir)
                        self.messages = msgs
                        self.mode = mode
                        if model_loaded:
                            self.model = model_loaded
                        self.set_internet_enabled(net_loaded, notify=False)
                        self.ui.render_message(
                            f"Loaded session '{self.session_id}' ({len(self.messages)} msgs)",
                            level="success",
                        )
                    else:
                        self.session_id = f"session_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"
                        self.messages = [{"role": "system", "content": self.get_system_prompt(self.mode, self.project_dir)}]
                    self.save_state()
                elif action == "add":
                    new_alias, new_path = self.ui.prompt_new_project_registration()
                    self.project_storage.register_project(new_alias, new_path)
                    self.project_dir = new_path
                    try:
                        os.chdir(new_path)
                    except Exception as e:
                        self.ui.render_message(f"Could not switch directory to {new_path}: {e}", level="error")
                    self.session_id = f"session_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"
                    self.messages = [{"role": "system", "content": self.get_system_prompt(self.mode, self.project_dir)}]
                    self.save_state()
                    self.ui.render_message(
                        f"Active project set to newly registered project '{new_alias}' ({new_path})",
                        level="success",
                    )
                elif action == "remove" and payload:
                    removed = self.project_storage.remove_project(payload)
                    if removed:
                        self.ui.render_message(f"Project '{payload}' removed from registry.", level="success")
                    else:
                        self.ui.render_message(f"Project '{payload}' not found in registry.", level="error")
                continue

            # Command: /sessions
            if user_input.lower() in ["/sessions", "sessions"]:
                available = self.storage.list_sessions(self.project_dir)
                if not available:
                    self.ui.render_message("No saved sessions found.", level="info")
                    continue
                chosen = self.ui.prompt_session_choice(available)
                if chosen:
                    self.session_id = chosen.id
                    msgs, mode, model_loaded, net_loaded = self.storage.load_session(self.session_id, self.project_dir)
                    self.messages = msgs
                    self.mode = mode
                    if model_loaded:
                        self.model = model_loaded
                    self.set_internet_enabled(net_loaded, notify=False)
                    self.ui.render_message(
                        f"Switched to session: {self.session_id} ({len(self.messages)} msgs, Mode: {self.mode.value.upper()})",
                        level="success",
                    )
                continue

            # Command: /restore
            if user_input.lower() in ["/restore", "restore"] or user_input.lower().startswith("/restore "):
                parts = user_input.split(maxsplit=1)
                target = parts[1].strip() if len(parts) > 1 else None
                res = self.backup.restore_file(target)
                print(f"\n{res}")
                continue

            # Command: /line_of_time [limit]
            if (
                user_input.lower() in ["/line_of_time", "line_of_time", "/timeline"]
                or user_input.lower().startswith("/line_of_time ")
                or user_input.lower().startswith("/timeline ")
            ):
                all_backups = self.backup.list_backups()
                if not all_backups:
                    self.ui.render_message("No backups found in .agent_backups.", level="info")
                    continue

                parts = user_input.split(maxsplit=1)
                arg = parts[1].strip().lower() if len(parts) > 1 else ""
                if arg == "all":
                    limit: Optional[int] = len(all_backups)
                elif arg.isdigit() and int(arg) >= 1:
                    limit = min(int(arg), len(all_backups))
                else:
                    limit = self.ui.prompt_backup_limit(len(all_backups))

                if limit is None:
                    continue

                shown = all_backups[:limit]
                chosen = self.ui.prompt_backup_timeline_selection(shown)
                if chosen:
                    res = self.backup.restore_backup_entry(chosen)
                    level = "success" if res.startswith("[✓]") else "error"
                    self.ui.render_message(res, level=level)
                continue

            # Command: /safety
            if user_input.lower() in ["/safety", "/rules", "safety"]:
                self.ui.render_safety_rules(NEVER_EXECUTE_RULES)
                continue

            # Command: /status
            if user_input.lower() in ["/status", "/info", "status", "info"]:
                net_str = "ENABLED" if self.internet_enabled else "DISABLED"
                print(
                    f"\n[Status] Model: {self.model} | Mode: {self.mode.value.upper()} | Internet: {net_str} | "
                    f"Session: {self.session_id} | Project: {self.project_dir} | Messages: {len(self.messages)}"
                )
                continue

            # Command: /reset
            if user_input.lower() in ["/reset", "/clear", "reset", "clear"]:
                self.session_id = f"session_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"
                self.messages = [{"role": "system", "content": self.get_system_prompt(self.mode, self.project_dir)}]
                self.last_plan = ""
                self.save_state()
                self.ui.render_message(f"Session reset to clean session: {self.session_id}", level="success")
                continue

            # Command: /plan
            if user_input.lower() in ["/plan", "plan"]:
                self._update_system_prompt(DevelopmentMode.PLAN)
                self.save_state()
                self.ui.render_message("Switched to PLAN mode. Write operations are safely blocked.", level="success")
                continue

            # Command: /mode
            if user_input.lower() in ["/mode", "mode"]:
                new_mode = self.ui.prompt_mode_switch(self.mode)
                if new_mode != self.mode:
                    self._update_system_prompt(new_mode)
                    self.save_state()
                continue

            # Command: /research [task]
            if user_input.lower() in ["/research", "research"] or user_input.lower().startswith("/research "):
                parts = user_input.split(maxsplit=1)
                task = parts[1].strip() if len(parts) > 1 else ""
                if not task:
                    try:
                        task = input("Enter feature/task to research and build (or press Enter to cancel): ").strip()
                    except (KeyboardInterrupt, EOFError):
                        continue
                    if not task:
                        continue

                if not self.search:
                    self.ui.render_message("No search adapter configured for /research.", level="error")
                    continue

                if not self.internet_enabled:
                    self.set_internet_enabled(True, notify=False)
                    self.ui.render_message("Auto-enabled DuckDuckGo search for Research-to-Code.", level="success")

                skill = ResearchToCodeSkill(llm=self.llm, search=self.search, ui=self.ui)
                result = skill.run(task=task, model=self.model, project_dir=self.project_dir)
                self.last_plan = result.plan
                self.ui.render_assistant_response(
                    f"### Research-to-Code Plan\n\n**Requirements:**\n{result.requirements}\n\n**Plan:**\n{result.plan}"
                )

                exec_mode = self.mode
                if self.mode == DevelopmentMode.PLAN:
                    exec_mode = self.ui.prompt_plan_execution(self.mode)
                    if exec_mode in [DevelopmentMode.AUTO, DevelopmentMode.ACCEPT]:
                        self._update_system_prompt(exec_mode)
                        self.save_state()

                if exec_mode in [DevelopmentMode.AUTO, DevelopmentMode.ACCEPT]:
                    self.ui.render_message("Step 5/5: Generating complete code from researched plan...", level="auto")
                    research_ctx = ResearchToCodeSkill.format_research_context(result.sources)
                    self._execute_approved_plan(result.plan, research_context=research_ctx)
                continue

            # Standard chat interaction
            self.messages.append({"role": "user", "content": user_input})
            self.process_turn()
            self.save_state()

            # Automatic plan acceptance prompt when in Plan Mode
            if self.mode == DevelopmentMode.PLAN:
                last_msg = self.messages[-1]
                self.last_plan = (
                    last_msg.get("content", "")
                    if isinstance(last_msg, dict)
                    else getattr(last_msg, "content", "")
                )
                exec_mode = self.ui.prompt_plan_execution(self.mode)
                if exec_mode in [DevelopmentMode.AUTO, DevelopmentMode.ACCEPT]:
                    self._update_system_prompt(exec_mode)
                    self.save_state()
                    self.ui.render_message(
                        f"Plan accepted! Starting project creation and modification in {self.mode.value.upper()} mode...",
                        level="auto",
                    )
                    self._execute_approved_plan(self.last_plan)
