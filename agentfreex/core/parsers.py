"""Domain parsers and text extraction utilities."""

import json
import re
from typing import List, Tuple
from agentfreex.core.models import ToolCall


def is_suspicious_placeholder(content: str) -> bool:
    """Identify placeholder or truncated text."""
    stripped = content.strip()
    placeholders = [
        "...", "/* ... */", "// ...", "# ...", "<!-- ... -->",
        "<html>...</html>", "{...}", "/* existing code */",
        "// existing code", "# existing code", "<!-- existing code -->",
    ]
    if stripped.lower() in [p.lower() for p in placeholders]:
        return True
    if len(stripped) < 30 and "..." in stripped:
        return True
    return False


def extract_tool_calls_from_text(content: str) -> List[ToolCall]:
    """Fallback parser for models that output JSON tool calls in text instead of native API tool_calls."""
    if not content:
        return []

    calls = []
    candidates = re.findall(r"\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}", content, re.DOTALL)
    for c in candidates:
        try:
            data = json.loads(c)
            if isinstance(data, dict) and "name" in data:
                args = data.get("parameters") or data.get("arguments") or {}
                if data.get("name") == "modify_file":
                    file_content = str(args.get("content", ""))
                    if is_suspicious_placeholder(file_content):
                        continue
                calls.append(ToolCall(name=data["name"], arguments=args))
        except Exception:
            continue
    return calls


def extract_files_from_markdown(text: str) -> List[Tuple[str, str]]:
    """Extract (filepath, code_content) pairs when models output code blocks in Markdown instead of calling modify_file."""
    found = []
    pattern = re.compile(r"```([a-zA-Z0-9_\-\.]*)\n([\s\S]*?)```")
    last_end = 0
    for match in pattern.finditer(text):
        preceding = text[last_end:match.start()]
        code = match.group(2)
        last_end = match.end()

        # Reject placeholder code blocks
        if is_suspicious_placeholder(code):
            continue

        # Look in preceding text for filename
        fn_match = re.search(r"[`'\"]([a-zA-Z0-9_\-\.\/]+\.[a-zA-Z0-9_\-]+)[`'\"]", preceding)
        if not fn_match:
            fn_match = re.search(r"(?:file|named|to|in)\s+([a-zA-Z0-9_\-\.\/]+\.[a-zA-Z0-9_\-]+)", preceding, re.IGNORECASE)

        if fn_match:
            filepath = fn_match.group(1).strip()
            if not any(filepath.endswith(x) for x in [".png", ".jpg", ".jpeg", ".git", ".exe"]):
                found.append((filepath, code))

    return found
