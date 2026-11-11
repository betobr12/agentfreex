"""JSON project registry adapter."""

import datetime
import json
import os
from typing import List, Optional
from agentfreex.core.models import ProjectMetadata
from agentfreex.core.ports.storage_port import ProjectStoragePort


class JsonProjectStorageAdapter(ProjectStoragePort):
    """Adapter managing persistent project registrations in ~/.agentfreex/projects.json."""

    def __init__(self, storage_path: Optional[str] = None):
        if storage_path:
            self.storage_path = storage_path
        else:
            home_dir = os.path.expanduser("~")
            self.storage_path = os.path.join(home_dir, ".agentfreex", "projects.json")

    def _load_data(self) -> List[dict]:
        if not os.path.exists(self.storage_path):
            return []
        try:
            with open(self.storage_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save_data(self, data: List[dict]) -> None:
        try:
            os.makedirs(os.path.dirname(self.storage_path), exist_ok=True)
            with open(self.storage_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4)
        except Exception as e:
            print(f"[!] Warning: Could not save project registry to {self.storage_path}: {e}")

    def list_projects(self) -> List[ProjectMetadata]:
        raw_list = self._load_data()
        projects: List[ProjectMetadata] = []
        for item in raw_list:
            if isinstance(item, dict) and "name" in item and "path" in item:
                projects.append(
                    ProjectMetadata(
                        name=item["name"],
                        path=item["path"],
                        registered_at=item.get("registered_at", ""),
                    )
                )
        return projects

    def get_project(self, name: str) -> Optional[ProjectMetadata]:
        for proj in self.list_projects():
            if proj.name.lower() == name.lower():
                return proj
        return None

    def register_project(self, name: str, path: str) -> ProjectMetadata:
        clean_path = os.path.abspath(os.path.expanduser(path))
        clean_name = name.strip()
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        raw_list = self._load_data()
        # Check if already exists by name or path
        updated = False
        for item in raw_list:
            if item.get("name", "").lower() == clean_name.lower():
                item["path"] = clean_path
                item["registered_at"] = timestamp
                updated = True
                break

        if not updated:
            raw_list.append({
                "name": clean_name,
                "path": clean_path,
                "registered_at": timestamp,
            })

        self._save_data(raw_list)
        return ProjectMetadata(name=clean_name, path=clean_path, registered_at=timestamp)

    def remove_project(self, name: str) -> bool:
        clean_name = name.strip().lower()
        raw_list = self._load_data()
        initial_len = len(raw_list)
        filtered = [item for item in raw_list if item.get("name", "").lower() != clean_name]

        if len(filtered) < initial_len:
            self._save_data(filtered)
            return True
        return False
