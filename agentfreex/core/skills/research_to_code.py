"""Research-to-Code Skill: 5-step web-researched feature implementation."""

import json
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from agentfreex.core.ports.llm_port import LLMPort
from agentfreex.core.ports.search_port import SearchPort
from agentfreex.core.ports.ui_port import UIPort
from agentfreex.core.repo_map import build_project_tree


@dataclass
class ResearchResult:
    """Structured output of Steps 1-4 of the Research-to-Code workflow."""
    task: str
    requirements: str
    queries: List[str] = field(default_factory=list)
    sources: List[Dict[str, str]] = field(default_factory=list)
    plan: str = ""


class ResearchToCodeSkill:
    """Orchestrates Research-to-Code: Deconstruct -> Queries -> Search & Clean -> Plan -> Code."""

    MAX_SOURCES = 3
    MAX_PAGE_CHARS = 1200
    MAX_TOTAL_CONTEXT_CHARS = 3500

    def __init__(self, llm: LLMPort, search: SearchPort, ui: UIPort):
        self.llm = llm
        self.search = search
        self.ui = ui

    def _ask_llm(self, model: str, system_prompt: str, user_prompt: str) -> str:
        """Send a single-turn text completion to the local LLM without tools."""
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        msg, _ = self.llm.chat(model=model, messages=messages, tools=[])
        return (msg.content or "").strip()

    def deconstruct_request(self, task: str, model: str) -> str:
        """Step 1: Break the user's task into clear technical requirements."""
        system_prompt = (
            "You are a senior software architect. Break down the user's feature request into "
            "concise technical requirements covering: Features, UI/Layout (if applicable), "
            "Core Logic, and Edge Cases. Keep it under 200 words."
        )
        try:
            requirements = self._ask_llm(model, system_prompt, f"Task: {task}")
            if requirements:
                return requirements
        except Exception as e:
            self.ui.render_message(f"Deconstruct step fallback ({e})", level="info")
        return f"- Features & Logic: Implement {task}\n- Edge Cases: Validate inputs and handle errors cleanly."

    @staticmethod
    def _parse_queries(raw_text: str, fallback_task: str) -> List[str]:
        """Extract 2-3 clean keyword queries from LLM output."""
        queries: List[str] = []

        # Try JSON array first if model outputted JSON
        try:
            parsed = json.loads(raw_text)
            if isinstance(parsed, list):
                queries = [str(q).strip().strip('"\'`') for q in parsed if str(q).strip()]
        except Exception:
            pass

        if not queries:
            for line in raw_text.splitlines():
                cleaned = re.sub(r"^\s*(?:[-*]|\d+[\.\)])\s*", "", line).strip()
                cleaned = cleaned.strip('"\'`')
                if cleaned and len(cleaned) >= 3:
                    queries.append(cleaned)

        # Keep 2-3 short focused queries
        queries = [q[:80] for q in queries if q][:3]
        if not queries:
            queries = [ResearchToCodeSkill._simplify_task_to_keywords(fallback_task)]
        return queries

    @staticmethod
    def _simplify_task_to_keywords(task: str) -> str:
        """Fallback keyword extractor when LLM query generation fails or returns no results."""
        stop_words = {
            "a", "an", "the", "create", "build", "make", "implement", "write", "add",
            "me", "for", "with", "using", "in", "on", "to", "that", "how", "please",
        }
        words = [w for w in re.findall(r"[a-zA-Z0-9_+-]+", task.lower()) if w not in stop_words]
        return " ".join(words[:4]) if words else task.strip()[:50]

    def generate_queries(self, task: str, requirements: str, model: str) -> List[str]:
        """Step 2: Generate 2-3 short, focused DuckDuckGo keyword queries."""
        system_prompt = (
            "Generate 2 to 3 short, focused web search keyword queries (3 to 6 words each) "
            "to find tutorials, design patterns, or reference implementations for this task. "
            "Output ONLY the queries, one per line, with no explanations."
        )
        user_prompt = f"Task: {task}\n\nRequirements:\n{requirements}"
        try:
            raw = self._ask_llm(model, system_prompt, user_prompt)
            return self._parse_queries(raw, task)
        except Exception:
            return [self._simplify_task_to_keywords(task)]

    def search_and_clean(self, task: str, queries: List[str]) -> List[Dict[str, str]]:
        """Step 3: Run DuckDuckGo queries, fetch top 1-3 pages, strip HTML, and cap context."""
        raw_candidates: List[Dict[str, str]] = []
        seen_urls = set()

        def _collect(query_list: List[str]) -> None:
            for q in query_list:
                try:
                    hits = self.search.search(q, max_results=3)
                except Exception:
                    hits = []
                for item in hits:
                    title = (item.get("title") or "").strip()
                    href = (item.get("href") or "").strip()
                    body = (item.get("body") or "").strip()
                    if not href or "search attempt failed" in body.lower() or "dependency missing" in title.lower():
                        continue
                    if href not in seen_urls:
                        seen_urls.add(href)
                        raw_candidates.append({"title": title or "Untitled", "href": href, "body": body})

        _collect(queries)

        # Graceful retry with simpler keyword query if DuckDuckGo returned nothing
        if not raw_candidates:
            simple_query = self._simplify_task_to_keywords(task)
            if simple_query and simple_query not in queries:
                self.ui.render_message(f"Retrying search with simpler query: '{simple_query}'", level="info")
                _collect([simple_query])

        top_results = raw_candidates[:self.MAX_SOURCES]
        cleaned_sources: List[Dict[str, str]] = []
        remaining_chars = self.MAX_TOTAL_CONTEXT_CHARS

        for item in top_results:
            if remaining_chars <= 100:
                break
            per_page_limit = min(self.MAX_PAGE_CHARS, remaining_chars)
            page_text = ""
            try:
                page_text = self.search.fetch_page(item["href"], max_chars=per_page_limit)
            except Exception:
                page_text = ""

            content = page_text if page_text else item["body"]
            if len(content) > per_page_limit:
                content = content[:per_page_limit].rstrip() + "..."

            remaining_chars -= len(content)
            cleaned_sources.append({
                "title": item["title"],
                "href": item["href"],
                "content": content,
            })

        return cleaned_sources

    @staticmethod
    def format_research_context(sources: List[Dict[str, str]]) -> str:
        """Format cleaned sources with Title and URL metadata for LLM prompts."""
        if not sources:
            return "(No external web results retrieved; use base engineering knowledge.)"
        blocks = []
        for idx, src in enumerate(sources, start=1):
            blocks.append(
                f"[{idx}] Title: {src['title']}\n"
                f"    URL: {src['href']}\n"
                f"    Content:\n{src['content']}"
            )
        return "\n\n".join(blocks)

    def synthesize_plan(
        self,
        task: str,
        requirements: str,
        sources: List[Dict[str, str]],
        model: str,
        project_dir: str,
    ) -> str:
        """Step 4: Combine requirements and cleaned web context into a numbered plan."""
        project_tree = build_project_tree(project_dir) if project_dir else "(unknown)"
        web_context = self.format_research_context(sources)
        system_prompt = (
            "You are a senior software architect. Combine the technical requirements and researched "
            "web context into a concise, actionable implementation plan.\n"
            "Output a clear numbered list of concrete steps (e.g., `1. Create/modify <file> - <short description>`). "
            "Cite relevant source titles/URLs briefly if helpful, and do NOT write full code yet."
        )
        user_prompt = (
            f"USER TASK: {task}\n\n"
            f"TECHNICAL REQUIREMENTS:\n{requirements}\n\n"
            f"RESEARCHED WEB CONTEXT:\n{web_context}\n\n"
            f"PROJECT STRUCTURE:\n{project_tree}"
        )
        try:
            plan = self._ask_llm(model, system_prompt, user_prompt)
            if plan:
                return plan
        except Exception as e:
            self.ui.render_message(f"Plan synthesis fallback ({e})", level="info")
        return f"1. Implement {task} cleanly based on requirements."

    def run(self, task: str, model: str, project_dir: str) -> ResearchResult:
        """Execute Steps 1 through 4 and return the ResearchResult."""
        self.ui.render_message("Step 1/5: Deconstructing request into technical requirements...", level="auto")
        requirements = self.deconstruct_request(task, model)

        self.ui.render_message("Step 2/5: Generating focused DuckDuckGo search queries...", level="auto")
        queries = self.generate_queries(task, requirements, model)
        self.ui.render_message(f"Queries: {', '.join(queries)}", level="info")

        self.ui.render_message("Step 3/5: Searching DuckDuckGo and cleaning top results...", level="auto")
        sources = self.search_and_clean(task, queries)
        if sources:
            self.ui.render_message(f"Collected {len(sources)} clean web source(s).", level="success")
        else:
            self.ui.render_message("No web results found; falling back to base model knowledge.", level="info")

        self.ui.render_message("Step 4/5: Synthesizing implementation plan...", level="auto")
        plan = self.synthesize_plan(task, requirements, sources, model, project_dir)

        return ResearchResult(
            task=task,
            requirements=requirements,
            queries=queries,
            sources=sources,
            plan=plan,
        )
