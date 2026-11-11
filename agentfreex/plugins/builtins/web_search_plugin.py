"""Built-in tool plugin: web_search via DuckDuckGo."""

from typing import Any, Callable, Dict, List, Optional, Tuple
from agentfreex.core.models import DevelopmentMode, ToolResult
from agentfreex.core.ports.search_port import SearchPort
from agentfreex.plugins.base import BaseToolPlugin


def web_search(query: str, max_results: int = 5) -> str:
    """Searches DuckDuckGo for documentation, libraries, code examples, or error solutions.

    Args:
        query (str): The search query or question to look up online.
        max_results (int): Maximum number of search results to retrieve (default: 5, max: 10).

    Returns:
        str: Markdown-formatted search results including title, URL, and summary snippet.
    """
    # Placeholder signature for LLM schema inspection
    return ""


class WebSearchPlugin(BaseToolPlugin):
    """Tool plugin for querying DuckDuckGo to understand user requests and fetch information."""

    def __init__(self, search_adapter: Optional[SearchPort] = None):
        if search_adapter is None:
            from agentfreex.adapters.search.duckduckgo_search_adapter import DuckDuckGoSearchAdapter
            self.search_adapter: SearchPort = DuckDuckGoSearchAdapter()
        else:
            self.search_adapter = search_adapter

    @property
    def name(self) -> str:
        return "web_search"

    @property
    def description(self) -> str:
        return (
            "Searches DuckDuckGo for live documentation, tutorials, libraries, "
            "code examples, or error solutions to help understand and fulfill requests."
        )

    @property
    def callable_func(self) -> Callable[..., Any]:
        return web_search

    def check_safety(self, args: Dict[str, Any], mode: DevelopmentMode) -> Tuple[bool, Optional[str]]:
        # Web searches are read-only and safe across all modes including PLAN
        return True, None

    def execute(self, args: Dict[str, Any]) -> ToolResult:
        query = args.get("query", "")
        if not query or not str(query).strip():
            return ToolResult(
                tool_name=self.name,
                content="Error: 'query' argument is required.",
                success=False,
            )

        clean_query = str(query).strip()
        try:
            max_results = int(args.get("max_results", 5))
        except (ValueError, TypeError):
            max_results = 5

        try:
            results = self.search_adapter.search(clean_query, max_results=max_results)
        except Exception as e:
            return ToolResult(
                tool_name=self.name,
                content=f"Error performing web search: {e}",
                success=False,
            )

        if not results:
            return ToolResult(
                tool_name=self.name,
                content=f"No results found on DuckDuckGo for: '{clean_query}'.",
                success=True,
            )

        output_lines = [f"### DuckDuckGo Search Results for: \"{clean_query}\"\n"]
        for idx, item in enumerate(results, start=1):
            title = item.get("title", "Untitled")
            href = item.get("href", "")
            body = item.get("body", "")
            link_str = f"[{title}]({href})" if href else f"**{title}**"
            output_lines.append(f"{idx}. {link_str}")
            if body:
                output_lines.append(f"   {body}\n")
            else:
                output_lines.append("\n")

        return ToolResult(
            tool_name=self.name,
            content="\n".join(output_lines).strip(),
            success=True,
        )
