"""DuckDuckGo Search Adapter implementing SearchPort."""

from typing import Dict, List
from agentfreex.core.ports.search_port import SearchPort


class DuckDuckGoSearchAdapter(SearchPort):
    """Adapter for querying the web via DuckDuckGo."""

    def search(self, query: str, max_results: int = 5) -> List[Dict[str, str]]:
        if not query or not query.strip():
            return []

        clean_query = query.strip()
        max_results = max(1, min(max_results, 10))

        # Try importing ddgs or duckduckgo_search
        DDGS_class = None
        try:
            from ddgs import DDGS
            DDGS_class = DDGS
        except ImportError:
            try:
                from duckduckgo_search import DDGS
                DDGS_class = DDGS
            except ImportError:
                return [{
                    "title": "Error: Dependency Missing",
                    "href": "",
                    "body": "DuckDuckGo search package ('ddgs') is not installed in the python environment.",
                }]

        # Backends to try in order of resilience: lite -> html -> api
        backends = ["lite", "html", "api"]
        last_error = ""

        for backend in backends:
            try:
                ddgs = DDGS_class()
                raw = list(ddgs.text(clean_query, backend=backend, max_results=max_results))
                if raw:
                    results: List[Dict[str, str]] = []
                    for item in raw:
                        title = item.get("title", "").strip()
                        href = item.get("href", "").strip()
                        body = item.get("body", "").strip()
                        if title or body:
                            results.append({
                                "title": title,
                                "href": href,
                                "body": body,
                            })
                    if results:
                        return results
            except Exception as e:
                last_error = str(e)
                continue

        if last_error:
            return [{
                "title": f"No results or search error for '{clean_query}'",
                "href": "",
                "body": f"DuckDuckGo search attempt failed: {last_error}",
            }]

        return []
