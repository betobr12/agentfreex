"""JSON session and memory persistence adapter."""

import datetime
import json
import os
from typing import Any, Dict, List
from agentfreex.core.models import DevelopmentMode, SessionMetadata
from agentfreex.core.ports.storage_port import SessionStoragePort


def _to_serializable(obj: Any) -> Any:
    """Recursively convert dataclasses, Pydantic models, and custom objects to JSON-serializable primitives."""
    if hasattr(obj, "to_dict") and callable(getattr(obj, "to_dict")):
        return obj.to_dict()
    if hasattr(obj, "model_dump") and callable(getattr(obj, "model_dump")):
        return obj.model_dump(exclude_none=True)
    if hasattr(obj, "dict") and callable(getattr(obj, "dict")):
        return obj.dict()
    if hasattr(obj, "__dict__"):
        return _to_serializable(obj.__dict__)
    if isinstance(obj, dict):
        return {k: _to_serializable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [_to_serializable(item) for item in obj]
    return obj


def _extract_preview(messages: List[Dict[str, Any]]) -> str:
    """Extract a short preview string from the first user message."""
    for m in messages:
        if isinstance(m, dict) and m.get("role") == "user":
            content = str(m.get("content", "")).strip().replace("\n", " ")
            return content[:40] + "..." if len(content) > 40 else content
    return "New Session"


class JsonSessionStorageAdapter(SessionStoragePort):
    """Adapter managing multi-session JSON storage and legacy agent_context.json sync."""

    def __init__(self, sessions_dir: str = ".agent_sessions", legacy_file: str = "agent_context.json"):
        self.sessions_dir = sessions_dir
        self.legacy_file = legacy_file

    def list_sessions(self, project_dir: str) -> List[SessionMetadata]:
        sessions: List[SessionMetadata] = []
        sess_dir = os.path.join(project_dir, self.sessions_dir)

        # 1. Read .agent_sessions/
        if os.path.exists(sess_dir):
            for fname in sorted(os.listdir(sess_dir), reverse=True):
                if fname.endswith(".json"):
                    fpath = os.path.join(sess_dir, fname)
                    try:
                        with open(fpath, "r", encoding="utf-8") as f:
                            data = json.load(f)
                            if isinstance(data, dict) and "messages" in data:
                                msgs = data["messages"]
                                raw_mode = data.get("mode", "plan").lower()
                                mode = DevelopmentMode(raw_mode) if raw_mode in ["plan", "accept", "auto"] else DevelopmentMode.PLAN
                                sessions.append(
                                    SessionMetadata(
                                        id=data.get("id", os.path.splitext(fname)[0]),
                                        created_at=data.get("updated_at") or data.get("created_at", ""),
                                        updated_at=data.get("updated_at", ""),
                                        model=data.get("model", ""),
                                        mode=mode,
                                        preview=data.get("preview", _extract_preview(msgs)),
                                        message_count=len(msgs),
                                        path=fpath,
                                    )
                                )
                    except Exception:
                        continue

        # 2. Check legacy agent_context.json
        legacy_path = os.path.join(project_dir, self.legacy_file)
        if os.path.exists(legacy_path):
            try:
                with open(legacy_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    msgs = data.get("messages", []) if isinstance(data, dict) else data
                    if isinstance(msgs, list) and len(msgs) > 1:
                        # Avoid duplicate if already covered in sessions
                        if not any(s.message_count == len(msgs) for s in sessions):
                            mtime = os.path.getmtime(legacy_path)
                            time_str = datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M")
                            raw_mode = "auto" if any("AUTO" in str(m) for m in msgs) else "plan"
                            sessions.append(
                                SessionMetadata(
                                    id="agent_context",
                                    created_at=time_str,
                                    updated_at=time_str,
                                    model="",
                                    mode=DevelopmentMode(raw_mode),
                                    preview=_extract_preview(msgs),
                                    message_count=len(msgs),
                                    path=legacy_path,
                                )
                            )
            except Exception:
                pass

        return sessions

    def load_session(
        self, session_id: str, project_dir: str
    ) -> tuple[List[Dict[str, Any]], DevelopmentMode, str, bool]:
        sess_dir = os.path.join(project_dir, self.sessions_dir)
        session_file = os.path.join(sess_dir, f"{session_id}.json")

        if os.path.exists(session_file):
            with open(session_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                msgs = data.get("messages", []) if isinstance(data, dict) else data
                raw_mode = data.get("mode", "plan").lower() if isinstance(data, dict) else "plan"
                model = data.get("model", "") if isinstance(data, dict) else ""
                net_enabled = bool(data.get("internet_enabled", False)) if isinstance(data, dict) else False
                mode = DevelopmentMode(raw_mode) if raw_mode in ["plan", "accept", "auto"] else DevelopmentMode.PLAN
                return msgs, mode, model, net_enabled

        # Check legacy
        legacy_path = os.path.join(project_dir, self.legacy_file)
        if os.path.exists(legacy_path):
            with open(legacy_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                msgs = data.get("messages", []) if isinstance(data, dict) else data
                raw_mode = "auto" if any("AUTO" in str(m) for m in msgs) else "plan"
                return msgs, DevelopmentMode(raw_mode), "", False

        return [], DevelopmentMode.PLAN, "", False

    def save_session(
        self,
        session_id: str,
        messages: List[Dict[str, Any]],
        mode: DevelopmentMode,
        model: str,
        project_dir: str,
        internet_enabled: bool = False,
    ) -> None:
        try:
            serializable_msgs = [_to_serializable(m) for m in messages]

            # 1. Update legacy agent_context.json
            legacy_path = os.path.join(project_dir, self.legacy_file)
            with open(legacy_path, "w", encoding="utf-8") as f:
                json.dump(serializable_msgs, f, indent=4)

            # 2. Update session file in .agent_sessions/
            sess_dir = os.path.join(project_dir, self.sessions_dir)
            os.makedirs(sess_dir, exist_ok=True)
            session_file = os.path.join(sess_dir, f"{session_id}.json")
            session_data = {
                "id": session_id,
                "updated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "model": model,
                "mode": mode.value,
                "internet_enabled": internet_enabled,
                "preview": _extract_preview(serializable_msgs),
                "messages": serializable_msgs,
            }
            with open(session_file, "w", encoding="utf-8") as f:
                json.dump(session_data, f, indent=4)
        except Exception as e:
            print(f"[!] Warning: Could not save session memory: {e}")
