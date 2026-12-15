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


def _normalize_tool_call_dict(data: object) -> List[ToolCall]:
    """Convert a parsed JSON object or list into normalized ToolCall instances."""
    results: List[ToolCall] = []

    if isinstance(data, list):
        for item in data:
            results.extend(_normalize_tool_call_dict(item))
        return results

    if not isinstance(data, dict):
        return results

    # Unwrap OpenAI-style {"type": "function", "function": {"name": ..., "arguments": ...}}
    if "function" in data and isinstance(data["function"], dict):
        data = data["function"]

    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        return results

    raw_args = data.get("arguments")
    if raw_args is None:
        raw_args = data.get("parameters")
    if raw_args is None:
        raw_args = {}

    if isinstance(raw_args, str):
        try:
            raw_args = json.loads(raw_args, strict=False)
        except Exception:
            raw_args = {}

    if not isinstance(raw_args, dict):
        return results

    if name == "modify_file":
        file_content = str(raw_args.get("content", ""))
        if is_suspicious_placeholder(file_content):
            return results

    results.append(ToolCall(name=name.strip(), arguments=raw_args))
    return results


def extract_tool_calls_from_text(content: str) -> List[ToolCall]:
    """Fallback parser for models that output JSON tool calls in text instead of native API tool_calls.

    Uses JSONDecoder(strict=False).raw_decode() so arbitrarily nested braces (e.g. CSS/JS/PHP/Python code
    inside modify_file content) and literal newlines in JSON strings are parsed reliably.
    """
    if not content:
        return []

    calls: List[ToolCall] = []
    decoder = json.JSONDecoder(strict=False)
    idx = 0
    length = len(content)

    while idx < length:
        ch = content[idx]
        if ch in "{[":
            try:
                obj, end_idx = decoder.raw_decode(content, idx)
                parsed = _normalize_tool_call_dict(obj)
                if parsed:
                    calls.extend(parsed)
                    idx = end_idx
                    continue
            except Exception:
                pass
        idx += 1

    return calls


KNOWN_CODE_EXTENSIONS = (
    "py|html|htm|css|scss|sass|less|js|mjs|cjs|ts|tsx|jsx|php|json|md|txt|sh|bash|zsh|"
    "sql|yml|yaml|toml|xml|svg|java|kt|c|cc|cpp|h|hpp|cs|go|rs|rb|pl|lua|r|swift|dart|"
    "vue|svelte|astro|env|ini|cfg|conf|dockerfile|makefile|gradle|properties"
)

SHELL_FENCE_LANGS = {"bash", "sh", "shell", "zsh", "console", "terminal", "cmd", "powershell", "ps1"}
NON_CODE_FENCE_LANGS = SHELL_FENCE_LANGS | {"text", "txt", "plaintext", "output", "log", "markdown", "md", "diff"}


def has_code_blocks(text: str) -> bool:
    """Return True if text contains at least one non-placeholder source code block."""
    if not text:
        return False
    pattern = re.compile(r"```([^\n]*)\n([\s\S]*?)```")
    for match in pattern.finditer(text):
        lang = match.group(1).strip().split(":")[0].split()[0].lower() if match.group(1).strip() else ""
        code = match.group(2)
        if lang in NON_CODE_FENCE_LANGS:
            continue
        if code.strip() and not is_suspicious_placeholder(code):
            return True
    return False


def extract_files_from_markdown(text: str) -> List[Tuple[str, str]]:
    """Extract (filepath, code_content) pairs when models output code blocks in Markdown instead of calling modify_file."""
    found = []
    pattern = re.compile(r"```([^\n]*)\n([\s\S]*?)```")
    last_end = 0
    for match in pattern.finditer(text):
        fence_info = match.group(1).strip()
        fence_lang = fence_info.split(":")[0].split()[0].lower() if fence_info else ""
        preceding = text[last_end:match.start()]
        code = match.group(2)
        last_end = match.end()

        # Reject placeholder code blocks
        if is_suspicious_placeholder(code):
            continue

        filepath = ""

        # 0. Check code fence header (e.g., ```python:app.py or ```index.html)
        if fence_info:
            m = re.search(r"(?:^|[:\s])([a-zA-Z0-9_\-\.\/]+\.[a-zA-Z0-9_\-]+)$", fence_info)
            if m:
                filepath = m.group(1).strip()

        # 1. Look at first line comment inside code block (e.g., # app.py, // index.js, <!-- index.html -->)
        if not filepath and code.strip():
            first_line = code.lstrip().splitlines()[0].strip()
            m = re.match(
                r"^(?:#|//|/\*|<!--)\s*(?:file\s*:\s*|arquivo\s*:\s*)?([a-zA-Z0-9_\-\.\/]+\.[a-zA-Z0-9_\-]+)\s*(?:\*/|-->)?$",
                first_line,
                re.IGNORECASE,
            )
            if m:
                filepath = m.group(1).strip()

        # 2. Look in preceding text for the LAST quoted/backticked filename closest to the code block
        if not filepath:
            matches = list(re.finditer(r"[`'\"]([a-zA-Z0-9_\-\.\/]+\.[a-zA-Z0-9_\-]+)[`'\"]", preceding))
            if matches:
                filepath = matches[-1].group(1).strip()

        # 3. Look for 'file/arquivo/named/to/in <filename>' (closest match, requiring word boundary)
        if not filepath:
            matches = list(
                re.finditer(
                    r"\b(?:file|arquivo|named|chamado|to|in|para)(?:\s+|\s*:\s*)([a-zA-Z0-9_\-\.\/]+\.[a-zA-Z0-9_\-]+)",
                    preceding,
                    re.IGNORECASE,
                )
            )
            if matches:
                filepath = matches[-1].group(1).strip()

        # 4. Look in the last 3 non-empty lines before the code block for any known source filename
        if not filepath:
            tail_lines = [ln for ln in preceding.splitlines() if ln.strip()][-3:]
            tail_text = "\n".join(tail_lines)
            ext_pattern = re.compile(
                rf"(?<![:\w/])(/?[a-zA-Z0-9_\-\.\/]+\.(?:{KNOWN_CODE_EXTENSIONS}))(?![\w])",
                re.IGNORECASE,
            )
            matches = list(ext_pattern.finditer(tail_text))
            if matches:
                filepath = matches[-1].group(1).strip()

        if filepath:
            # Skip shell command snippets unless the target file is actually a shell script
            if fence_lang in SHELL_FENCE_LANGS and not any(
                filepath.lower().endswith(ext) for ext in (".sh", ".bash", ".zsh", ".bat", ".ps1")
            ):
                continue
            if not any(filepath.lower().endswith(x) for x in [".png", ".jpg", ".jpeg", ".git", ".exe"]):
                found.append((filepath, code))

    return found


def extract_plan_steps(plan_text: str) -> List[str]:
    """Extract ordered numbered steps from a markdown plan, ignoring fenced code blocks."""
    if not plan_text or not plan_text.strip():
        return []

    steps: List[str] = []
    in_code_block = False
    step_pattern = re.compile(r"^\s*(?:\*\*)?(\d+)[\.\)](?:\*\*)?\s+(.+?)\s*$")

    for raw_line in plan_text.splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue

        # Only match top-level or lightly indented numbered steps (avoid deeply nested sub-lists)
        leading_spaces = len(raw_line) - len(raw_line.lstrip(" "))
        if leading_spaces >= 4:
            continue

        match = step_pattern.match(raw_line)
        if match:
            step_num = match.group(1)
            step_body = match.group(2).strip()
            if step_body:
                steps.append(f"{step_num}. {step_body}")

    return steps
