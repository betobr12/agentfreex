"""Abstract Ports for Session Storage and File Backups."""

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional
from agentfreex.core.models import BackupEntry, DevelopmentMode, ProjectMetadata, SessionMetadata


class ProjectStoragePort(ABC):
    """Port for managing registered project paths and aliases."""

    @abstractmethod
    def list_projects(self) -> List[ProjectMetadata]:
        """List all registered projects."""
        pass

    @abstractmethod
    def get_project(self, name: str) -> Optional[ProjectMetadata]:
        """Look up a project by alias name."""
        pass

    @abstractmethod
    def register_project(self, name: str, path: str) -> ProjectMetadata:
        """Register or update a project path with an alias."""
        pass

    @abstractmethod
    def remove_project(self, name: str) -> bool:
        """Remove a project from the registry."""
        pass


class SessionStoragePort(ABC):
    """Port for persisting and retrieving conversation sessions."""

    @abstractmethod
    def list_sessions(self, project_dir: str) -> List[SessionMetadata]:
        """List all available saved sessions for a given project directory."""
        pass

    @abstractmethod
    def load_session(
        self, session_id: str, project_dir: str
    ) -> tuple[List[Dict[str, Any]], DevelopmentMode, str, bool]:
        """Load messages, mode, model, and internet_enabled for a session ID."""
        pass

    @abstractmethod
    def save_session(
        self,
        session_id: str,
        messages: List[Dict[str, Any]],
        mode: DevelopmentMode,
        model: str,
        project_dir: str,
        internet_enabled: bool = False,
    ) -> None:
        """Persist session data to disk."""
        pass


class BackupPort(ABC):
    """Port for automated file backups and restorations."""

    @abstractmethod
    def backup_file(self, filepath: str) -> Optional[str]:
        """Create a backup of a file before modification. Return backup path if created."""
        pass

    @abstractmethod
    def restore_file(self, filepath: Optional[str] = None) -> str:
        """Restore the latest backup of a file or list backups."""
        pass

    def list_backups(self, limit: Optional[int] = None, filepath: Optional[str] = None) -> List[BackupEntry]:
        """List chronological backup snapshots (newest first)."""
        return []

    def restore_backup_entry(self, entry: BackupEntry, target_path: Optional[str] = None) -> str:
        """Restore a specific BackupEntry snapshot."""
        return "Error: Timeline restore is not supported by this backup adapter."
