# AgentFreeX

```
 █████╗  ██████╗ ███████╗███╗   ██╗████████╗███████╗██████╗ ███████╗███████╗██╗  ██╗
██╔══██╗██╔════╝ ██╔════╝████╗  ██║╚══██╔══╝██╔════╝██╔══██╗██╔════╝██╔════╝╚██╗██╔╝
███████║██║  ███╗█████╗  ██╔██╗ ██║   ██║   █████╗  ██████╔╝█████╗  █████╗   ╚███╔╝ 
██╔══██║██║   ██║██╔══╝  ██║╚██╗██║   ██║   ██╔══╝  ██╔══██╗██╔══╝  ██╔══╝   ██╔██╗ 
██║  ██║╚██████╔╝███████╗██║ ╚████║   ██║   ██║     ██║  ██║███████╗███████╗██╔╝ ██╗
╚═╝  ╚═╝ ╚═════╝ ╚══════╝╚═╝  ╚═══╝   ╚═╝   ╚═╝     ╚═╝  ╚═╝╚══════╝╚══════╝╚═╝  ╚═╝
                                                     by betobr12
                                                     https://github.com/betobr12
```

**AgentFreeX** is an autonomous, plan-driven local AI developer agent powered by [Ollama](https://ollama.ai) on Linux / Pop!_OS. It operates locally on your machine with zero external cloud dependencies, giving you complete privacy and high-speed coding workflows.

Built from the ground up using **Ports and Adapters (Hexagonal Architecture)** combined with a **Modular Plugin Architecture**, AgentFreeX cleanly isolates its domain core from LLM runtimes, storage mechanisms, UI presentations, and external tools.

> [!CAUTION]
> **Important Notice & Disclaimer:**  
> AgentFreeX can autonomously modify files and execute terminal commands on your system. **Its usage should be strictly restricted to an isolated development environment inside a Virtual Machine (VM)** (never on production systems or critical host machines).  
> Despite built-in safety guardrails and automatic backups, AI models can behave unpredictably. **Use this tool at your own risk — the author is not responsible for any data loss, system damage, security issues, or any other problems caused by the agent.**

---

## 🚀 Key Features

- **Local LLM Integration**: Connects directly to local Ollama models (`qwen2.5-coder`, `deepseek-coder`, `llama3.1`, etc.).
- **Interactive Model Switcher (`/models`)**: Switch active local LLM models dynamically inside the chat without restarting.
- **Optional DuckDuckGo Internet Search (`/enable_internet`, `/seek`)**:
  - Live internet access powered by DuckDuckGo without requiring any API keys.
  - Offline by default for maximum privacy and local autonomy.
  - Dynamic prompt indicator (`[User | 🌐 Internet ON]: `) gives clear visual confirmation on every turn.
  - Direct search with `/seek <query>` displays live results and synthesizes answers.
  - The agent autonomously invokes `web_search` to understand complex requests, check modern documentation, research libraries, and fix errors.
- **Project Registry & Aliases (`/projects`)**: Register projects with custom alias names and switch between projects on the fly. Persists globally in `~/.agentfreex/projects.json`.
- **Session Persistence (`/sessions`)**: Automatically saves conversation history, mode states, model choice, and internet preferences in `.agent_sessions/`. Resume past sessions seamlessly.
- **Three Development Modes**:
  - **Plan Mode**: Read-only exploration and planning. Safe commands only (`ls`, `cat`, `git status`). File modifications are strictly blocked.
  - **Accept Mode**: Interactive approval workflow. Asks `[y/N]` before modifying files or executing terminal commands.
  - **Auto Mode**: Autonomous execution. Automatically performs tool calls and writes project code to fulfill requests.
- **Automated Plan Acceptance Flow**: When in Plan Mode, generating a plan triggers an immediate prompt asking whether to accept and execute the plan automatically.
- **Safety Backups & Restore (`/restore`)**:
  - Automatically creates a timestamped backup copy in `.agent_backups/` before any file modification.
  - Restore previous file versions anytime using `/restore [filename]`.
  - Placeholder protection prevents destructive writes when open models output placeholders like `// ...` or `<html>...</html>`.

---

## 🏛️ Architecture

AgentFreeX follows **Hexagonal Architecture (Ports and Adapters)** and a **Modular Plugin System**:

```
agentfreex/
├── core/                         # Domain Hexagon (Business Logic)
│   ├── models.py                 # Core domain dataclasses (Message, ToolCall, Modes)
│   ├── parsers.py                # Pure domain markdown/code parser
│   ├── agent.py                  # AgentCore orchestrator
│   └── ports/                    # Port interfaces (Abstract Base Classes)
│       ├── llm_port.py           # LLMPort
│       ├── search_port.py        # SearchPort
│       ├── storage_port.py       # SessionStoragePort, BackupPort, ProjectStoragePort
│       └── ui_port.py            # UIPort
│
├── adapters/                     # Secondary & Primary Adapters (Infrastructure)
│   ├── llm/
│   │   └── ollama_adapter.py     # Ollama API adapter
│   ├── search/
│   │   └── duckduckgo_search_adapter.py  # DuckDuckGo search adapter (lite -> html -> api)
│   ├── storage/
│   │   ├── json_session_storage.py  # Session persistence
│   │   ├── json_project_storage.py  # Global project registry (~/.agentfreex/projects.json)
│   │   └── file_backup_adapter.py   # Automated backup & restore
│   └── ui/
│       ├── ansi.py               # ANSI color formatting & branding art
│       └── cli_ui_adapter.py     # Interactive terminal CLI UI
│
├── plugins/                      # Modular Tool Plugin System
│   ├── base.py                   # PluginPort abstract interface
│   ├── registry.py               # Dynamic PluginRegistry
│   └── builtins/                 # Built-in tool plugins
│       ├── read_file_plugin.py
│       ├── modify_file_plugin.py
│       ├── execute_command_plugin.py
│       └── web_search_plugin.py
│
└── local_agent.py                # Composition Root (wires adapters, plugins & runs core)
```

---

## 📦 Requirements & Installation

### Prerequisites
- **Linux** (e.g., Pop!_OS, Ubuntu, Debian, Fedora)
- **Python 3.10+**
- **Ollama**: Installed and running locally
  ```bash
  # Check Ollama status
  systemctl status ollama
  # Or start Ollama manually
  ollama serve
  ```
  Pull one or more coding models:
  ```bash
  ollama pull qwen2.5-coder:7b
  ollama pull deepseek-coder:6.7b
  ```

### Installation
Clone the repository:
```bash
git clone https://github.com/betobr12/agentfreex.git
cd agentfreex
```

Set up virtual environment (Linux PEP 668 compliant):
```bash
python3 -m venv .venv
./.venv/bin/pip install ollama ddgs
```

*(Note: `local_agent.py` automatically detects and invokes `.venv` if available.)*

---

## ⚡ Quickstart

Launch AgentFreeX:
```bash
python3 local_agent.py
```

### Startup Flow:
1. **Model Selection**: Choose which local Ollama model to load.
2. **Project Selection**:
   - Select an existing registered project from the list.
   - Or type `+` to register a new project path and alias.
3. **Session Discovery**: Resume an existing project session or start a new session.
4. **Mode Selection**: Choose Plan, Accept, or Auto mode.
5. **Chat**: You are ready to start coding!

---

## 💬 In-Chat Commands

Type these commands directly in the `[User]:` prompt:

| Command | Description |
| :--- | :--- |
| `/help`, `help` | Display current session status and available commands |
| `/enable_internet [query]` | Enable DuckDuckGo web search (optionally execute a search immediately) |
| `/disable_internet` | Disable live web search (offline mode) |
| `/internet` | Toggle live internet search on or off |
| `/seek [query]`, `/search [query]` | Search DuckDuckGo directly (inline or interactive prompt), auto-enables internet, and answers query |
| `/research [task]` | Run the 5-step Research-to-Code skill (deconstruct, search, clean, plan, build) |
| `/models`, `models` | List all local Ollama models and switch active model on the fly |
| `/projects`, `projects` | List registered projects, switch active project, add new alias/path, or remove |
| `/sessions`, `sessions` | List saved sessions for active project and switch between them |
| `/mode`, `mode` | Switch mode between Plan, Accept, and Auto |
| `/plan`, `plan` | Instantly switch to Plan Mode (read-only research & planning) |
| `/restore [file]` | Restore a file from automatic backups (`.agent_backups/`) |
| `/line_of_time [n]` | Define how many backups to view, list numbered timeline snapshots, and select one to recover |
| `/safety`, `/rules` | Display the list of 'Never Execute' destructive command guardrails |
| `/status`, `/info` | Show active model, mode, internet status, session ID, and project path |
| `/reset`, `/clear` | Clear conversation memory and start a fresh session |
| `exit`, `quit` | Terminate the agent session |

---

## 🌐 Internet Search & Seeking

AgentFreeX includes a resilient search adapter for DuckDuckGo:
- **Resilient Multi-Backend Fallback**: Automatically cascades across `lite` ➔ `html` ➔ `api` backends to prevent rate-limiting or anti-bot blocks without requiring external API keys.
- **Visual Prompt Indicator**: The prompt dynamically displays `[User | 🌐 Internet ON]: ` when live search is active, and reverts to `[User]: ` when offline.
- **Direct Search Command (`/seek` or `/search`)**:
  - **Inline Search**: Type `/seek <query>` (e.g. `/seek Pop!_OS 24.04 release date`) to search immediately.
  - **Interactive Search**: Type `/seek` alone and the agent will prompt you:
    ```text
    Enter search query (or press Enter to cancel): Pop!_OS 24.04 release date
    ```
  - **Auto-Activation**: If internet search is currently disabled, running `/seek` will automatically enable it.
  - **Live Context Synthesis**: Search results (titles, links, snippets) are displayed in the terminal and fed to the LLM to answer the query with live data.
- **Autonomous Tool Invocation**: When internet search is enabled, the `web_search` tool is automatically exposed to the local LLM with system prompt instructions to search online for documentation, library syntax, and error solutions.
- **Session Persistence**: Your internet search preference (`ENABLED` / `DISABLED`) is saved in the session and restored automatically when you resume work.

---

## 📂 Project Management & Aliases (`/projects`)

AgentFreeX lets you manage multiple local coding projects effortlessly:
- **Project Aliases**: Assign readable aliases (e.g., `modeltest`, `web-app`, `api-service`) to project paths. Persisted in `~/.agentfreex/projects.json`.
- **Startup Selection**: On startup, choose from your registered projects by number, or enter `+` to register a new one.
- **In-Chat Switching (`/projects`)**:
  - Displays registered projects with an `[ACTIVE]` indicator.
  - Select `[1-N]` to switch projects on the fly (changes directory, loads project sessions, and updates the prompt).
  - Select `[+]` to register a new project path and alias.
  - Select `[-]` to remove a project from the registry.

---

## 🔄 Dynamic Model Switching (`/models`)

Switch between different Ollama models without restarting your session:
- Type `/models` at any time to list all models available in your local Ollama daemon.
- The active model is marked with `[ACTIVE]`.
- Enter the number of the model you wish to use, or press `Enter` to cancel.
- The session state updates immediately.

---

## 🛡️ Safety & Backups

- **"Never Execute" Destructive Command Guardrails (`/safety`)**: Strictly blocks catastrophic OS, filesystem, disk, power, permission, and network commands across **all** modes (`Plan`, `Accept`, and `Auto`):
  - **Filesystem Destruction**: `rm -rf /`, `rm -rf /*`, `rm -rf ~`, `rm -rf $HOME`, `rm --no-preserve-root`, `find / -delete`, `mv /* /dev/null`
  - **Disk & Partition Destruction**: `mkfs*`, `wipefs`, `fdisk`, `parted`, `dd ... of=/dev/*`, `> /dev/sda`
  - **Fork Bombs**: `:(){ :|:& };:` and infinite background loops
  - **System Power Disruption**: `shutdown`, `reboot`, `poweroff`, `halt`, `systemctl poweroff|reboot`
  - **Permission Sabotage**: `chmod -R 777 /`, `chown -R ... /`, `chmod 000 /`
  - **Remote Code Execution**: `curl ... | bash`, `wget ... | sh`
  - **Kernel & Critical File Sabotage**: `> /proc/sysrq-trigger`, `> /etc/passwd|shadow|sudoers`
  - **Mass Process & Firewall Lockout**: `kill -9 -1`, `killall5`, `iptables -F`, `ufw disable`
  - **Git Destruction**: `git push --force` / `-f`, `git push origin --delete main`, `git reset --hard`, `git clean -fd`, `git checkout -- .`, `git restore .`, `git branch -D`, `git filter-branch`, `git reflog expire --expire=now`, `rm -rf .git`
  - **SQL Destruction**: `DROP DATABASE`, `DROP SCHEMA`, `DROP TABLE`, `TRUNCATE TABLE`, `DELETE FROM <table>` (without `WHERE`), `UPDATE <table> SET ...` (without `WHERE`)
- **File Backup**: Every call to `modify_file` makes a copy of the target file into `.agent_backups/<filename>.<timestamp>.bak` before modifying it.
- **Restore Command**: Run `/restore <filename>` to inspect previous backups and restore cleanly with one click.
- **Placeholder Shield**: Detects when an LLM hallucinated short placeholder text (`// TODO`, `/* rest of code */`, `<html>...</html>`) and rejects replacing full files with placeholders.
- **Plan Enforcement**: In Plan Mode, writing files or running modifying commands is strictly rejected.

---

## 🔌 Creating Custom Plugins

AgentFreeX tools are implemented as modular plugins implementing `PluginPort`:

```python
from agentfreex.plugins.base import PluginPort
from agentfreex.core.models import DevelopmentMode
from agentfreex.core.ports.ui_port import UIPort

class MyCustomPlugin(PluginPort):
    @property
    def name(self) -> str:
        return "my_custom_tool"

    @property
    def description(self) -> str:
        return "Does something custom in the project"

    @property
    def parameters(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "param1": {"type": "string", "description": "Parameter description"}
            },
            "required": ["param1"]
        }

    def execute(self, arguments: dict, mode: DevelopmentMode, ui: UIPort) -> str:
        # Implementation logic here
        return "Success"
```

Register your plugin in `local_agent.py`:
```python
plugin_registry.register_plugin(MyCustomPlugin())
```

---

## 🧪 Testing

Run the automated test suite (42 unit & integration tests) using Python's standard `unittest`:
```bash
./.venv/bin/python3 -m unittest discover tests
```

---

## 👤 Author

Developed by **betobr12**  
GitHub: [https://github.com/betobr12](https://github.com/betobr12)

---

## 📄 License

This project is open-source and available under the [MIT License](LICENSE).
