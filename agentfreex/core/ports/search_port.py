"""Abstract Port for Web Search."""

from abc import ABC, abstractmethod
from typing import Dict, List


class SearchPort(ABC):
    """Port interface for web search providers (e.g. DuckDuckGo)."""

    @abstractmethod
    def search(self, query: str, max_results: int = 5) -> List[Dict[str, str]]:
        """Search the web for the given query.

        Args:
            query: The search term or phrase.
            max_results: Maximum number of search results to retrieve.

        Returns:
            List of dicts containing 'title', 'href', and 'body'.
        """
        pass

    def fetch_page(self, url: str, max_chars: int = 1800) -> str:
        """Fetch a webpage and return clean, stripped text/Markdown within max_chars.

        Adapters may override this to scrape and clean HTML pages. Returns empty
        string when fetching is unsupported or fails.
        """
        return ""
