"""Abstract Port for User Interface."""

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional
from agentfreex.core.models import BackupEntry, DevelopmentMode, ProjectMetadata, SessionMetadata


class UIPort(ABC):
    """Port for user interaction, input prompting, and output rendering."""

    @abstractmethod
    def render_banner(self) -> None:
        """Render the application ANSI logo and header."""
        pass

    @abstractmethod
    def render_help(
        self,
        model: str,
        mode: DevelopmentMode,
        project_dir: str,
        session_id: str,
        internet_enabled: bool = False,
    ) -> None:
        """Display help information and command listings."""
        pass

    @abstractmethod
    def prompt_model(self, available_models: List[str]) -> str:
        """Prompt user to select a model from available models."""
        pass

    @abstractmethod
    def prompt_model_switch(self, available_models: List[str], current_model: str) -> str:
        """Prompt user to switch active model on demand."""
        pass

    @abstractmethod
    def prompt_project_selection(self, registered_projects: List[ProjectMetadata]) -> tuple[str, str]:
        """Prompt user to choose from registered projects or register a new one. Returns (name, path)."""
        pass

    @abstractmethod
    def prompt_new_project_registration(self) -> tuple[str, str]:
        """Prompt user to register a project path and alias name. Returns (name, path)."""
        pass

    @abstractmethod
    def prompt_project_management(
        self,
        registered_projects: List[ProjectMetadata],
        active_path: str,
    ) -> tuple[str, Optional[Any]]:
        """Interactive project menu for /projects command. Returns (action, payload)."""
        pass

    @abstractmethod
    def prompt_project_dir(self) -> str:
        """Prompt user to select or create a target project directory."""
        pass

    @abstractmethod
    def prompt_session_choice(self, sessions: List[SessionMetadata]) -> Optional[SessionMetadata]:
        """Ask if user wants to resume an existing session, and return selected session or None."""
        pass

    @abstractmethod
    def prompt_mode(self) -> DevelopmentMode:
        """Prompt user to select development mode (Plan, Accept, Auto)."""
        pass

    @abstractmethod
    def prompt_mode_switch(self, current_mode: DevelopmentMode) -> DevelopmentMode:
        """Prompt user to switch development mode on demand."""
        pass

    @abstractmethod
    def prompt_plan_execution(self, current_mode: DevelopmentMode) -> DevelopmentMode:
        """Prompt user immediately after a plan is created to accept and execute."""
        pass

    @abstractmethod
    def prompt_tool_approval(self, tool_name: str, args: Dict[str, Any]) -> bool:
        """Prompt user for approval before executing a tool in Accept Mode."""
        pass

    @abstractmethod
    def render_tool_output(self, tool_name: str, result: str) -> None:
        """Render the output of a tool execution."""
        pass

    @abstractmethod
    def render_assistant_response(self, content: str) -> None:
        """Render the assistant text response."""
        pass

    @abstractmethod
    def prompt_user_input(
        self,
        internet_enabled: bool = False,
        mode: Optional[DevelopmentMode] = None,
    ) -> str:
        """Prompt user for the next message/command."""
        pass

    @abstractmethod
    def render_message(self, message: str, level: str = "info") -> None:
        """Render a system status or notification message."""
        pass

    @abstractmethod
    def render_safety_rules(self, rules: List[Any]) -> None:
        """Display the list of 'never execute' destructive action rules."""
        pass

    def prompt_backup_limit(self, total_available: int, default_limit: int = 10) -> Optional[int]:
        """Prompt user for how many backup entries to display in /line_of_time."""
        return min(total_available, default_limit)

    def prompt_backup_timeline_selection(self, backups: List[BackupEntry]) -> Optional[BackupEntry]:
        """Display numbered backup timeline and let user pick one to recover."""
        return None
