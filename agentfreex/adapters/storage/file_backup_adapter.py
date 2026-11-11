"""File backup and restoration adapter."""

import datetime
import os
import shutil
from typing import Optional
from agentfreex.core.ports.storage_port import BackupPort


class FileBackupAdapter(BackupPort):
    """Adapter managing automatic file backups in .agent_backups."""

    def __init__(self, backups_dir: str = ".agent_backups"):
        self.backups_dir = backups_dir

    def backup_file(self, filepath: str) -> Optional[str]:
        if not os.path.exists(filepath) or not os.path.isfile(filepath):
            return None

        try:
            os.makedirs(self.backups_dir, exist_ok=True)
            fname = os.path.basename(filepath)
            tstamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_path = os.path.join(self.backups_dir, f"{fname}_{tstamp}.bak")
            shutil.copy2(filepath, backup_path)
            latest_path = os.path.join(self.backups_dir, f"{fname}.latest.bak")
            shutil.copy2(filepath, latest_path)
            return backup_path
        except Exception:
            return None

    def restore_file(self, filepath: Optional[str] = None) -> str:
        if not os.path.exists(self.backups_dir):
            return "No backups found."

        if filepath:
            fname = os.path.basename(filepath)
            latest = os.path.join(self.backups_dir, f"{fname}.latest.bak")
            if os.path.exists(latest):
                shutil.copy2(latest, filepath)
                return f"[✓] Restored '{filepath}' from latest backup."

            backups = [f for f in sorted(os.listdir(self.backups_dir), reverse=True) if f.startswith(fname)]
            if backups:
                chosen = os.path.join(self.backups_dir, backups[0])
                shutil.copy2(chosen, filepath)
                return f"[✓] Restored '{filepath}' from backup ({backups[0]})."
            return f"No backup found for '{filepath}'."

        backups = sorted(os.listdir(self.backups_dir), reverse=True)
        if not backups:
            return "No backups found."

        lines = ["Available backups in .agent_backups:"]
        for b in backups[:10]:
            lines.append(f" • {b}")
        lines.append("\nUsage: /restore <filepath>")
        return "\n".join(lines)
