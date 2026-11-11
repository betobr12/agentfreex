"""Core Domain Agent implementing the Hexagonal Architecture orchestrator."""

import datetime
import os
from typing import Any, Dict, List, Optional
from agentfreex.core.models import DevelopmentMode, Message, SessionMetadata, ToolCall
from agentfreex.core.parsers import extract_files_from_markdown
from agentfreex.core.ports.llm_port import LLMPort
from agentfreex.core.ports.storage_port import BackupPort, ProjectStoragePort, SessionStoragePort
from agentfreex.core.ports.ui_port import UIPort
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
    ):
        self.llm = llm
        self.storage = storage
        self.backup = backup
        self.ui = ui
        self.plugins = plugins
        self.project_storage = project_storage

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
        internet_tool_info = (
            "\n6. You have access to the `web_search` tool (powered by DuckDuckGo). "
            "Use it whenever needed to search the web to understand user requests, look up official documentation, "
            "find modern code examples, verify library syntax, or troubleshoot errors."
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
                "and output a step-by-step markdown plan."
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
            f"5. Plan logically, handle errors gracefully, and explain your changes clearly.{internet_tool_info}"
        )

    def set_internet_enabled(self, enabled: bool) -> None:
        """Toggle DuckDuckGo internet search and update LLM prompt and tools."""
        self.internet_enabled = enabled
        self.plugins.set_plugin_enabled("web_search", enabled)
        new_system_prompt = self.get_system_prompt(self.mode, self.project_dir)
        if self.messages and isinstance(self.messages[0], dict) and self.messages[0].get("role") == "system":
            self.messages[0]["content"] = new_system_prompt

        status_str = "ENABLED" if enabled else "DISABLED"
        detail = (
            "You can now call the `web_search` tool to search DuckDuckGo for live documentation, answers, and libraries."
            if enabled
            else "The `web_search` tool is now disabled."
        )
        self.messages.append({
            "role": "system",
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
            "role": "system",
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

    def _execute_direct_search(self, query: str) -> None:
        """Directly query DuckDuckGo, display results, and process with assistant."""
        self.ui.render_message(f"Searching DuckDuckGo for: '{query}'...", level="auto")
        plugin = self.plugins.get_plugin("web_search")
        if not plugin:
            self.ui.render_message("Web search plugin not found.", level="error")
            return

        res = plugin.execute({"query": query, "max_results": 5})
        self.ui.render_tool_output(f"web_search -> '{query}'", res.content)

        prompt = (
            f"Here are the live DuckDuckGo web search results for '{query}':\n\n"
            f"{res.content}\n\n"
            "Please analyze these live search results to understand and answer the request thoroughly."
        )
        self.messages.append({"role": "user", "content": prompt})
        self.process_turn()
        self.save_state()

    def process_turn(self, max_iterations: int = 10) -> None:
        """Run an iterative agent turn with tool execution."""
        callable_tools = self.plugins.get_callable_tools()

        for _ in range(max_iterations):
            try:
                assistant_msg, tool_calls = self.llm.chat(
                    model=self.model,
                    messages=self.messages,
                    tools=callable_tools,
                )
            except Exception as e:
                self.ui.render_message(f"Error calling LLM: {e}", level="error")
                break

            if tool_calls:
                self.messages.append(assistant_msg.to_dict())

                for tc in tool_calls:
                    result_content = self.plugins.dispatch(tc, self.mode, self.ui)
                    self.ui.render_tool_output(tc.name, result_content)
                    self.messages.append({
                        "role": "tool",
                        "content": result_content,
                        "name": tc.name,
                    })
            else:
                self.ui.render_assistant_response(assistant_msg.content)
                self.messages.append(assistant_msg.to_dict())

                # Safety Net: If model is in AUTO or ACCEPT mode and outputted code blocks for files
                # instead of calling modify_file, parse and write them to disk.
                if self.mode in [DevelopmentMode.AUTO, DevelopmentMode.ACCEPT]:
                    detected_files = extract_files_from_markdown(assistant_msg.content)
                    if detected_files:
                        self.ui.render_message(
                            f"Auto-detected {len(detected_files)} project file(s) in response. Writing to disk...",
                            level="auto",
                        )
                        for fpath, fcontent in detected_files:
                            fake_tc = ToolCall(
                                name="modify_file",
                                arguments={"filepath": fpath, "content": fcontent},
                            )
                            res_content = self.plugins.dispatch(fake_tc, self.mode, self.ui)
                            self.ui.render_tool_output(f"modify_file -> {fpath}", res_content)
                            self.messages.append({
                                "role": "tool",
                                "content": res_content,
                                "name": "modify_file",
                            })
                break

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
            if net_loaded:
                self.set_internet_enabled(True)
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
            user_input = self.ui.prompt_user_input(self.internet_enabled)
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
                user_input.lower().startswith("/seek")
                or user_input.lower().startswith("seek")
                or user_input.lower().startswith("/search")
                or user_input.lower().startswith("search")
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
                        self.set_internet_enabled(net_loaded)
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
                    self.set_internet_enabled(net_loaded)
                    self.ui.render_message(
                        f"Switched to session: {self.session_id} ({len(self.messages)} msgs, Mode: {self.mode.value.upper()})",
                        level="success",
                    )
                continue

            # Command: /restore
            if user_input.lower().startswith("/restore") or user_input.lower().startswith("restore"):
                parts = user_input.split(maxsplit=1)
                target = parts[1].strip() if len(parts) > 1 else None
                res = self.backup.restore_file(target)
                print(f"\n{res}")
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
                    auto_instruction = (
                        "The plan below has been approved. Execute this exact plan now.\n\n"
                        f"### APPROVED PLAN:\n{self.last_plan}\n\n"
                        "INSTRUCTIONS:\n"
                        "1. Call `modify_file` for each file specified in the approved plan to write them to disk.\n"
                        "2. Do NOT change the plan or switch technologies.\n"
                        "3. Begin creating the files immediately."
                    )
                    self.messages.append({"role": "user", "content": auto_instruction})
                    self.process_turn()
                    self.save_state()
