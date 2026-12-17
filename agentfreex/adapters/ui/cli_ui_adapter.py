"""CLI implementation of the UIPort."""

import os
import sys
from typing import Any, Dict, List, Optional
from agentfreex.adapters.ui.ansi import (
    BANNER,
    ANSI_RESET,
    ANSI_CYAN_BOLD,
    ANSI_MAGENTA_BOLD,
    ANSI_YELLOW_BOLD,
    ANSI_GREEN_BOLD,
    ANSI_RED_BOLD,
    ANSI_GRAY,
)
from agentfreex.core.models import BackupEntry, DevelopmentMode, ProjectMetadata, SessionMetadata
from agentfreex.core.ports.ui_port import UIPort


class CLIUIAdapter(UIPort):
    """Adapts terminal I/O into the application UIPort."""

    def render_banner(self) -> None:
        print("\n" + BANNER)

    def render_help(
        self,
        model: str,
        mode: DevelopmentMode,
        project_dir: str,
        session_id: str,
        internet_enabled: bool = False,
    ) -> None:
        print("\n" + "=" * 55)
        print("                SYSTEM COMMANDS & HELP               ")
        print("=" * 55)
        print(" /help, help       - Display this list of available commands")
        print(" /enable_internet  - Enable DuckDuckGo web search to research online")
        print(" /disable_internet - Disable DuckDuckGo web search")
        print(" /seek <query>     - Search DuckDuckGo directly and answer query")
        print(" /research [task]  - Research-to-Code skill (search, clean, plan, build)")
        print(" /models           - List and switch between local Ollama models")
        print(" /projects         - List, switch, register, or remove projects")
        print(" /sessions         - List saved sessions and switch between them")
        print(" /restore [file]   - Restore a file from automatic backup (.agent_backups)")
        print(" /line_of_time [n] - Browse numbered backup timeline and recover a snapshot")
        print(" /safety           - Show 'Never Execute' destructive command guardrails")
        print(" /mode, mode       - Switch mode between Plan, Accept, and Auto")
        print(" /plan, plan       - Switch immediately to Plan Mode (read-only)")
        print(" /status, /info    - Show current model, mode, session, and project path")
        print(" /reset, /clear    - Clear conversation memory to start fresh")
        print(" exit, quit        - Terminate the agent session")
        print("-" * 55)
        print(" CURRENT SESSION STATUS:")
        print(f" • Active Model:   {model}")
        print(f" • Active Mode:    {mode.value.upper()}")
        print(f" • Session ID:     {session_id}")
        print(f" • Target Project: {project_dir}")
        net_status = f"{ANSI_GREEN_BOLD}ENABLED{ANSI_RESET}" if internet_enabled else "DISABLED"
        print(f" • Internet Search: {net_status}")
        print("=" * 55)

    def prompt_model(self, available_models: List[str]) -> str:
        print("\n==========================================")
        print("        OLLAMA LOCAL MODEL SELECTION      ")
        print("==========================================")
        for idx, name in enumerate(available_models, start=1):
            print(f"[{idx}] {name}")

        while True:
            try:
                choice = input(f"\nSelect a model [1-{len(available_models)}]: ").strip()
            except (KeyboardInterrupt, EOFError):
                print("\nExiting.")
                sys.exit(0)

            if choice.isdigit():
                index = int(choice)
                if 1 <= index <= len(available_models):
                    selected = available_models[index - 1]
                    print(f"{ANSI_GREEN_BOLD}[✓]{ANSI_RESET} Selected model: {selected}")
                    return selected
            print(f"[!] Invalid selection. Please enter a number between 1 and {len(available_models)}.")

    def prompt_model_switch(self, available_models: List[str], current_model: str) -> str:
        if not available_models:
            print("[!] No local models available in Ollama runtime.")
            return current_model

        print("\n" + "=" * 55)
        print("             SWITCH LOCAL OLLAMA MODEL            ")
        print("=" * 55)
        for idx, name in enumerate(available_models, start=1):
            active_flag = f" {ANSI_GREEN_BOLD}[ACTIVE]{ANSI_RESET}" if name == current_model else ""
            print(f"[{idx}] {name}{active_flag}")
        print("=" * 55)
        print(" [Press Enter to keep current model]")

        while True:
            try:
                choice = input(f"Select a model [1-{len(available_models)}, or Enter]: ").strip()
            except (KeyboardInterrupt, EOFError):
                return current_model

            if not choice:
                return current_model

            if choice.isdigit():
                index = int(choice)
                if 1 <= index <= len(available_models):
                    selected = available_models[index - 1]
                    if selected != current_model:
                        print(f"{ANSI_GREEN_BOLD}[✓]{ANSI_RESET} Switched model to: {selected}")
                    return selected
            print(f"[!] Invalid selection. Please enter a number between 1 and {len(available_models)}.")

    def prompt_project_dir(self) -> str:
        print("\n==========================================")
        print("        TARGET PROJECT DIRECTORY          ")
        print("==========================================")
        try:
            current_cwd = os.getcwd()
        except Exception:
            current_cwd = "."
        while True:
            try:
                user_path = input(f"Enter project path [default: . ({current_cwd})]: ").strip()
            except (KeyboardInterrupt, EOFError):
                print("\nExiting.")
                sys.exit(0)

            if not user_path:
                project_path = current_cwd
            else:
                project_path = os.path.abspath(os.path.expanduser(user_path))

            if not os.path.exists(project_path):
                try:
                    create_choice = input(f"Directory '{project_path}' does not exist. Create it? [Y/n]: ").strip().lower()
                except (KeyboardInterrupt, EOFError):
                    print("\nExiting.")
                    sys.exit(0)

                if create_choice in ["", "y", "yes"]:
                    try:
                        os.makedirs(project_path, exist_ok=True)
                        print(f"{ANSI_GREEN_BOLD}[✓]{ANSI_RESET} Created directory: {project_path}")
                    except Exception as e:
                        print(f"[!] Could not create directory: {e}")
                        continue
                else:
                    continue

            if not os.path.isdir(project_path):
                print(f"[!] '{project_path}' is not a directory. Please enter a valid directory.")
                continue

            try:
                os.chdir(project_path)
                print(f"{ANSI_GREEN_BOLD}[✓]{ANSI_RESET} Active project directory set to: {project_path}")
                return project_path
            except Exception as e:
                print(f"[!] Could not switch to directory: {e}")

    def prompt_new_project_registration(self) -> tuple[str, str]:
        print("\n==========================================")
        print("        REGISTER NEW PROJECT PATH         ")
        print("==========================================")
        try:
            current_cwd = os.getcwd()
        except Exception:
            current_cwd = "."
        while True:
            try:
                user_path = input(f"Enter project path [default: . ({current_cwd})]: ").strip()
            except (KeyboardInterrupt, EOFError):
                print("\nExiting.")
                sys.exit(0)

            if not user_path:
                project_path = current_cwd
            else:
                project_path = os.path.abspath(os.path.expanduser(user_path))

            if not os.path.exists(project_path):
                try:
                    create_choice = input(f"Directory '{project_path}' does not exist. Create it? [Y/n]: ").strip().lower()
                except (KeyboardInterrupt, EOFError):
                    print("\nExiting.")
                    sys.exit(0)

                if create_choice in ["", "y", "yes"]:
                    try:
                        os.makedirs(project_path, exist_ok=True)
                        print(f"{ANSI_GREEN_BOLD}[✓]{ANSI_RESET} Created directory: {project_path}")
                    except Exception as e:
                        print(f"[!] Could not create directory: {e}")
                        continue
                else:
                    continue

            if not os.path.isdir(project_path):
                print(f"[!] '{project_path}' is not a directory. Please enter a valid directory.")
                continue

            default_name = os.path.basename(os.path.normpath(project_path)) or "project"
            while True:
                try:
                    alias = input(f"Enter project alias/name [default: {default_name}]: ").strip()
                except (KeyboardInterrupt, EOFError):
                    print("\nExiting.")
                    sys.exit(0)

                if not alias:
                    alias = default_name

                if alias:
                    print(f"{ANSI_GREEN_BOLD}[✓]{ANSI_RESET} Project registered: '{alias}' -> {project_path}")
                    return alias, project_path
                print("[!] Project alias cannot be empty.")

    def prompt_project_selection(self, registered_projects: List[ProjectMetadata]) -> tuple[str, str]:
        if not registered_projects:
            return self.prompt_new_project_registration()

        print("\n==========================================")
        print("        TARGET PROJECT SELECTION          ")
        print("==========================================")
        print("Registered Projects:")
        for idx, p in enumerate(registered_projects, start=1):
            print(f"[{idx}] {p.name} ({p.path})")
        print("[+] Register a new project path")
        print("=" * 42)

        while True:
            try:
                choice = input(f"Select project [1-{len(registered_projects)} or +]: ").strip()
            except (KeyboardInterrupt, EOFError):
                print("\nExiting.")
                sys.exit(0)

            if choice in ["+", "n", "new"]:
                return self.prompt_new_project_registration()

            if choice.isdigit():
                idx = int(choice)
                if 1 <= idx <= len(registered_projects):
                    selected = registered_projects[idx - 1]
                    print(f"{ANSI_GREEN_BOLD}[✓]{ANSI_RESET} Selected project: {selected.name} ({selected.path})")
                    return selected.name, selected.path

            print(f"[!] Invalid selection. Please enter 1-{len(registered_projects)} or +.")

    def prompt_project_management(
        self, registered_projects: List[ProjectMetadata], active_path: str
    ) -> tuple[str, Optional[Any]]:
        print("\n" + "=" * 55)
        print("                 PROJECT MANAGEMENT                   ")
        print("=" * 55)
        if not registered_projects:
            print("No registered projects found.")
        else:
            for idx, p in enumerate(registered_projects, start=1):
                norm_p = os.path.normpath(p.path)
                norm_active = os.path.normpath(active_path)
                active_flag = f" {ANSI_GREEN_BOLD}[ACTIVE]{ANSI_RESET}" if norm_p == norm_active else ""
                print(f"[{idx}] {p.name} ({p.path}){active_flag}")
        print("=" * 55)
        print(" Options:")
        print("  [1-N] Switch to project")
        print("  [+]   Register and switch to a new project")
        print("  [-]   Remove a project from registry")
        print("  [Enter] Keep current project")
        print("-" * 55)

        try:
            choice = input("Select an option [1-N, +, -, or Enter]: ").strip()
        except (KeyboardInterrupt, EOFError):
            return "stay", None

        if not choice:
            return "stay", None

        if choice in ["+", "add"]:
            return "add", None

        if choice in ["-", "del", "remove", "rm"]:
            if not registered_projects:
                print("[!] No projects to remove.")
                return "stay", None

            try:
                rm_choice = input(f"Enter project number [1-{len(registered_projects)}] or alias to remove: ").strip()
            except (KeyboardInterrupt, EOFError):
                return "stay", None

            if rm_choice.isdigit():
                rm_idx = int(rm_choice)
                if 1 <= rm_idx <= len(registered_projects):
                    return "remove", registered_projects[rm_idx - 1].name
            # Check by alias name
            for p in registered_projects:
                if p.name.lower() == rm_choice.lower():
                    return "remove", p.name
            print(f"[!] Project '{rm_choice}' not found.")
            return "stay", None

        if choice.isdigit():
            idx = int(choice)
            if 1 <= idx <= len(registered_projects):
                return "switch", registered_projects[idx - 1]

        print("[!] Invalid option.")
        return "stay", None

    def prompt_session_choice(self, sessions: List[SessionMetadata]) -> Optional[SessionMetadata]:
        if not sessions:
            return None

        print("\n==========================================")
        print("            SESSION SELECTION             ")
        print("==========================================")
        print("Do you want select a session?")
        print("[1] Yes (select an existing session)")
        print("[2] No (start a new session)")

        while True:
            try:
                choice = input("\nSelect [1-2, default: 1]: ").strip()
            except (KeyboardInterrupt, EOFError):
                print("\nExiting.")
                sys.exit(0)

            if not choice or choice == "1":
                return self._select_session_from_list(sessions)
            elif choice == "2":
                return None
            print("[!] Invalid option. Please enter 1 or 2.")

    def _select_session_from_list(self, sessions: List[SessionMetadata]) -> SessionMetadata:
        print("\n=======================================================")
        print("                  AVAILABLE SESSIONS                   ")
        print("=======================================================")
        for idx, s in enumerate(sessions, start=1):
            time_info = f" | {s.created_at}" if s.created_at else ""
            mode_info = f" | Mode: {s.mode.value.upper()}"
            preview = f" | \"{s.preview}\""
            print(f"[{idx}] {s.id}{time_info}{mode_info} ({s.message_count} msgs){preview}")
        print("=" * 55)

        while True:
            try:
                choice = input(f"\nSelect a session [1-{len(sessions)}]: ").strip()
            except (KeyboardInterrupt, EOFError):
                print("\nExiting.")
                sys.exit(0)

            if choice.isdigit():
                idx = int(choice)
                if 1 <= idx <= len(sessions):
                    selected = sessions[idx - 1]
                    print(f"{ANSI_GREEN_BOLD}[✓]{ANSI_RESET} Selected session: {selected.id}")
                    return selected
            print(f"[!] Invalid selection. Please enter a number between 1 and {len(sessions)}.")

    def prompt_mode(self) -> DevelopmentMode:
        print("\n==========================================")
        print("          DEVELOPMENT MODE MENU           ")
        print("==========================================")
        print("[1] Plan Mode (Exploration only. Agent can read files and run safe commands like 'ls' or 'cat'. No modifications allowed.)")
        print("[2] Accept Mode (Interactive. Agent must ask for [Y/N] user approval before executing ANY tool.)")
        print("[3] Auto Mode (Autonomous. Agent executes all tool calls immediately without asking.)")

        mode_map = {
            "1": DevelopmentMode.PLAN,
            "2": DevelopmentMode.ACCEPT,
            "3": DevelopmentMode.AUTO,
        }

        while True:
            try:
                choice = input("\nSelect mode [1-3]: ").strip()
            except (KeyboardInterrupt, EOFError):
                print("\nExiting.")
                sys.exit(0)

            if choice in mode_map:
                selected_mode = mode_map[choice]
                print(f"{ANSI_GREEN_BOLD}[✓]{ANSI_RESET} Activated mode: {selected_mode.value.upper()}")
                return selected_mode
            print("[!] Invalid selection. Please enter 1, 2, or 3.")

    def prompt_mode_switch(self, current_mode: DevelopmentMode) -> DevelopmentMode:
        print("\n" + "-" * 50)
        print(f" [Switch Development Mode] Current mode: {current_mode.value.upper()}")
        print(" [1] Plan Mode   (Exploration only, safe commands, no file writes)")
        print(" [2] Accept Mode (Interactive: ask [Y/N] before modifying files/commands)")
        print(" [3] Auto Mode   (Autonomous: execute modifications/commands immediately)")
        print(" [Press Enter to keep current mode]")
        print("-" * 50)

        mode_map = {
            "1": DevelopmentMode.PLAN,
            "2": DevelopmentMode.ACCEPT,
            "3": DevelopmentMode.AUTO,
        }

        try:
            choice = input("Select mode [1-3, or Enter to continue]: ").strip()
        except (KeyboardInterrupt, EOFError):
            return current_mode

        if choice in mode_map:
            new_mode = mode_map[choice]
            if new_mode != current_mode:
                print(f"{ANSI_GREEN_BOLD}[✓]{ANSI_RESET} Switched development mode to: {new_mode.value.upper()}")
                return new_mode
        return current_mode

    @staticmethod
    def _flush_stdin() -> None:
        """Discard stale buffered keypresses/newlines before critical interactive prompts."""
        try:
            if sys.stdin and sys.stdin.isatty():
                import termios
                termios.tcflush(sys.stdin, termios.TCIFLUSH)
        except Exception:
            pass

    def prompt_plan_execution(self, current_mode: DevelopmentMode) -> DevelopmentMode:
        self._flush_stdin()
        print("\n" + "=" * 55)
        print(" 📋 PLAN CREATED - DO YOU WANT TO EXECUTE THIS PLAN?")
        print("=" * 55)
        print(" [1] Accept & Execute in Auto Mode   (Autonomous file creation/edits)")
        print(" [2] Accept & Execute in Accept Mode (Interactive: approve [Y/N] each action)")
        print(" [3] Keep in Plan Mode              (Refine plan, safe commands only)")
        print("=" * 55)

        mode_map = {
            "1": DevelopmentMode.AUTO,
            "2": DevelopmentMode.ACCEPT,
            "3": DevelopmentMode.PLAN,
        }

        while True:
            try:
                choice = input("Select an option [1-3, default: 1]: ").strip()
            except (KeyboardInterrupt, EOFError):
                return current_mode

            if not choice:
                choice = "1"

            if choice in mode_map:
                return mode_map[choice]
            print("[!] Invalid choice. Please enter 1, 2, or 3.")

    def prompt_tool_approval(self, tool_name: str, args: Dict[str, Any]) -> bool:
        self._flush_stdin()
        display_args = {
            k: (f"<{len(v)} chars>" if isinstance(v, str) and len(v) > 120 else v)
            for k, v in (args or {}).items()
        }
        print(f"\n[{ANSI_YELLOW_BOLD}⚠️ Agent wants to execute: {tool_name} with args: {display_args}{ANSI_RESET}]")
        while True:
            try:
                approval = input("Allow execution? [y/n]: ").strip().lower()
            except (KeyboardInterrupt, EOFError):
                return False
            if approval in ["y", "yes"]:
                return True
            if approval in ["n", "no"]:
                return False
            print("[!] Please enter 'y' to allow or 'n' to deny.")

    def render_tool_output(self, tool_name: str, result: str) -> None:
        print(f"[{ANSI_CYAN_BOLD}Tool Output ({tool_name}){ANSI_RESET}]:\n{result}\n" + "-" * 40)

    def render_assistant_response(self, content: str) -> None:
        print(f"\n[{ANSI_MAGENTA_BOLD}🤖 Assistant{ANSI_RESET}]:\n{content}")

    def prompt_user_input(
        self,
        internet_enabled: bool = False,
        mode: Optional[DevelopmentMode] = None,
    ) -> str:
        parts = ["User"]
        if mode is not None:
            mode_label = mode.value.upper()
            if mode == DevelopmentMode.ACCEPT:
                parts.append(f"{ANSI_YELLOW_BOLD}{mode_label}{ANSI_RESET}")
            elif mode == DevelopmentMode.AUTO:
                parts.append(f"{ANSI_GREEN_BOLD}{mode_label}{ANSI_RESET}")
            else:
                parts.append(f"{ANSI_CYAN_BOLD}{mode_label}{ANSI_RESET}")
        if internet_enabled:
            parts.append(f"{ANSI_CYAN_BOLD}🌐 Internet ON{ANSI_RESET}")
        prompt_tag = f"[{' | '.join(parts)}]: "
        try:
            return input(f"\n{prompt_tag}").strip()
        except (KeyboardInterrupt, EOFError):
            print("\n\nSession terminated by user.")
            sys.exit(0)

    def render_message(self, message: str, level: str = "info") -> None:
        if level == "auto":
            print(f"\n[{ANSI_YELLOW_BOLD}⚡ {message}{ANSI_RESET}]")
        elif level == "success":
            print(f"{ANSI_GREEN_BOLD}[✓]{ANSI_RESET} {message}")
        elif level == "error":
            print(f"{ANSI_RED_BOLD}[ERROR]{ANSI_RESET} {message}")
        else:
            print(f"{message}")

    def render_safety_rules(self, rules: List[Any]) -> None:
        print("\n" + "=" * 65)
        print(f" {ANSI_RED_BOLD}🛡️  NEVER EXECUTE - DESTRUCTIVE COMMAND GUARDRAILS{ANSI_RESET}")
        print("=" * 65)
        print(" These commands are strictly blocked in ALL modes (Plan, Accept, Auto):\n")
        current_cat = None
        for idx, rule in enumerate(rules, start=1):
            if rule.category != current_cat:
                current_cat = rule.category
                print(f" {ANSI_YELLOW_BOLD}[{current_cat}]{ANSI_RESET}")
            print(f"   {idx:2d}. {rule.rule_id}: {rule.description}")
            print(f"       {ANSI_GRAY}Blocked e.g.: {rule.example}{ANSI_RESET}")
        print("=" * 65)

    def prompt_backup_limit(self, total_available: int, default_limit: int = 10) -> Optional[int]:
        if total_available <= 0:
            return None
        suggested = min(default_limit, total_available)
        while True:
            try:
                raw = input(
                    f"How many backups would you like to view? [1-{total_available}, 'all', default: {suggested}, or 'q' to cancel]: "
                ).strip().lower()
            except (KeyboardInterrupt, EOFError):
                return None

            if not raw:
                return suggested
            if raw in ["q", "quit", "cancel", "0"]:
                return None
            if raw == "all":
                return total_available
            if raw.isdigit():
                val = int(raw)
                if val >= 1:
                    return min(val, total_available)
            print(f"[!] Please enter a positive number, 'all', or press Enter for {suggested}.")

    def prompt_backup_timeline_selection(self, backups: List[BackupEntry]) -> Optional[BackupEntry]:
        if not backups:
            return None

        print("\n" + "=" * 65)
        print(f" {ANSI_CYAN_BOLD}⏳ LINE OF TIME - BACKUP SNAPSHOTS{ANSI_RESET}")
        print("=" * 65)
        for idx, b in enumerate(backups, start=1):
            print(
                f" [{idx}] {b.timestamp} | {b.original_filename} "
                f"({b.size_bytes} bytes) {ANSI_GRAY}[{b.backup_filename}]{ANSI_RESET}"
            )
        print("=" * 65)

        while True:
            try:
                choice = input(f"Select a backup to recover [1-{len(backups)}, or Enter to cancel]: ").strip()
            except (KeyboardInterrupt, EOFError):
                return None

            if not choice:
                return None

            if choice.isdigit():
                idx = int(choice)
                if 1 <= idx <= len(backups):
                    return backups[idx - 1]
            print(f"[!] Invalid selection. Please enter a number between 1 and {len(backups)}, or press Enter to cancel.")
