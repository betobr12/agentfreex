"""DuckDuckGo Search Adapter implementing SearchPort."""

import html as html_lib
import re
from typing import Dict, List
from agentfreex.core.ports.search_port import SearchPort

_NOISY_TAGS = ("script", "style", "noscript", "nav", "header", "footer", "aside", "form", "iframe", "svg")
_NOISY_ATTR_RE = re.compile(r"(?:^|[\s_-])(?:nav|menu|sidebar|footer|header|cookie|banner|advert|ads|promo)(?:$|[\s_-])", re.I)


def clean_html_to_text(raw_html: str, max_chars: int = 1800) -> str:
    """Strip HTML tags, scripts, navs, ads, and boilerplate, returning compact clean text."""
    if not raw_html or not raw_html.strip():
        return ""

    text = ""
    try:
        from lxml import html as lxml_html
        doc = lxml_html.fromstring(raw_html)
        for tag in _NOISY_TAGS:
            for el in doc.xpath(f"//{tag}"):
                el.drop_tree()
        for el in list(doc.xpath("//*[@class or @id]")):
            attr_val = f"{el.get('class', '')} {el.get('id', '')}"
            if _NOISY_ATTR_RE.search(attr_val):
                parent = el.getparent()
                if parent is not None:
                    el.drop_tree()
        # Prefer <main> or <article> if available and substantial
        main_nodes = doc.xpath("//main | //article")
        target = main_nodes[0] if main_nodes else doc
        text = target.text_content()
    except Exception:
        # Regex fallback if lxml parsing fails
        stripped = re.sub(r"<(script|style|nav|header|footer|aside)[^>]*>[\s\S]*?</\1>", " ", raw_html, flags=re.I)
        stripped = re.sub(r"<[^>]+>", " ", stripped)
        text = html_lib.unescape(stripped)

    # Collapse excessive whitespace & blank lines
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    cleaned = "\n".join(ln for ln in lines if ln)
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars].rstrip() + "..."
    return cleaned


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

    def fetch_page(self, url: str, max_chars: int = 1800) -> str:
        """Fetch a webpage and return clean, stripped text within max_chars."""
        if not url or not url.strip().startswith(("http://", "https://")):
            return ""

        headers = {
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
        try:
            import httpx
            with httpx.Client(follow_redirects=True, timeout=8.0, headers=headers) as client:
                resp = client.get(url.strip())
                if resp.status_code >= 400:
                    return ""
                content_type = resp.headers.get("content-type", "").lower()
                if "html" not in content_type and "text" not in content_type:
                    return ""
                return clean_html_to_text(resp.text, max_chars=max_chars)
        except Exception:
            return ""
