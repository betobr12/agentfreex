"""Lightweight project directory tree generator for LLM context."""

import os
from typing import List, Set

IGNORED_DIRS: Set[str] = {
    ".git",
    "node_modules",
    "vendor",
    "__pycache__",
    ".venv",
    "venv",
    "dist",
    "build",
    ".idea",
    ".vscode",
}


def build_project_tree(
    project_dir: str,
    max_depth: int = 3,
    max_entries: int = 60,
) -> str:
    """Generate a compact directory tree string for the given project directory.

    Args:
        project_dir: Root directory path to inspect.
        max_depth: Maximum directory recursion depth (default: 3).
        max_entries: Maximum number of file/directory lines to emit (default: 60).

    Returns:
        Compact multi-line string representing the repository layout.
    """
    if not project_dir or not os.path.isdir(project_dir):
        return "(directory not found)"

    lines: List[str] = []
    truncated = False

    def _walk(current_dir: str, depth: int) -> None:
        nonlocal truncated
        if truncated or depth > max_depth:
            return

        try:
            with os.scandir(current_dir) as it:
                entries = sorted(
                    it,
                    key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()),
                )
        except OSError:
            return

        indent = "  " * (depth - 1)
        for entry in entries:
            if len(lines) >= max_entries:
                truncated = True
                return

            is_dir = entry.is_dir(follow_symlinks=False)
            if is_dir and entry.name in IGNORED_DIRS:
                continue

            suffix = "/" if is_dir else ""
            lines.append(f"{indent}{entry.name}{suffix}")

            if is_dir and depth < max_depth:
                _walk(entry.path, depth + 1)
                if truncated:
                    return

    _walk(project_dir, 1)

    if not lines:
        return "(empty directory)"

    if truncated:
        lines.append("... (more files omitted)")

    return "\n".join(lines)
