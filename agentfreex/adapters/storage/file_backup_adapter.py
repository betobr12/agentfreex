"""File backup and restoration adapter."""

import datetime
import os
import re
import shutil
from typing import List, Optional
from agentfreex.core.models import BackupEntry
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
        lines.append("\nUsage: /restore <filepath> or /line_of_time")
        return "\n".join(lines)

    def list_backups(self, limit: Optional[int] = None, filepath: Optional[str] = None) -> List[BackupEntry]:
        """List chronological backup snapshots (newest first), excluding *.latest.bak duplicates."""
        if not os.path.exists(self.backups_dir) or not os.path.isdir(self.backups_dir):
            return []

        target_name = os.path.basename(filepath) if filepath else None
        entries: List[tuple] = []
        pattern = re.compile(r"^(.+)_(\d{8}_\d{6})\.bak$")

        for fname in os.listdir(self.backups_dir):
            if not fname.endswith(".bak") or fname.endswith(".latest.bak"):
                continue
            full_path = os.path.join(self.backups_dir, fname)
            if not os.path.isfile(full_path):
                continue

            match = pattern.match(fname)
            if match:
                orig_name = match.group(1)
                raw_ts = match.group(2)
                try:
                    dt = datetime.datetime.strptime(raw_ts, "%Y%m%d_%H%M%S")
                    ts_display = dt.strftime("%Y-%m-%d %H:%M:%S")
                except ValueError:
                    ts_display = raw_ts
            else:
                orig_name = fname[:-4] if fname.endswith(".bak") else fname
                mtime = os.path.getmtime(full_path)
                ts_display = datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S")

            if target_name and orig_name != target_name:
                continue

            stat = os.stat(full_path)
            entry = BackupEntry(
                backup_filename=fname,
                original_filename=orig_name,
                timestamp=ts_display,
                backup_path=full_path,
                size_bytes=stat.st_size,
            )
            entries.append((stat.st_mtime, fname, entry))

        entries.sort(key=lambda item: (item[0], item[1]), reverse=True)
        result = [item[2] for item in entries]
        if limit is not None and limit > 0:
            return result[:limit]
        return result

    def restore_backup_entry(self, entry: BackupEntry, target_path: Optional[str] = None) -> str:
        """Restore a specific BackupEntry snapshot to disk."""
        if not entry or not os.path.exists(entry.backup_path):
            return f"Error: Backup file '{getattr(entry, 'backup_path', '')}' no longer exists."

        dest = target_path or entry.original_filename
        try:
            parent_dir = os.path.dirname(dest)
            if parent_dir:
                os.makedirs(parent_dir, exist_ok=True)
            shutil.copy2(entry.backup_path, dest)
            return f"[✓] Restored '{dest}' from timeline backup ({entry.backup_filename}) [{entry.timestamp}]."
        except Exception as e:
            return f"Error restoring '{dest}': {e}"
