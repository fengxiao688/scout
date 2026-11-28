"""Agent tools.

web_search goes through the Tavily *connector* (Sprites gateway) when one is
configured -- the Sprite never holds a Tavily key. save_briefing writes to
the persistent disk via BriefingStore. Both are exposed to the LLM as
OpenAI-style function tools.
"""

from __future__ import annotations

import json

from .gateway import Connector, GatewayError
from .store import BriefingStore

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the web for current facts. Returns titles, "
                           "URLs and short excerpts. Use for anything that "
                           "may have changed or that you are unsure about.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "max_results": {"type": "integer", "default": 5},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_briefing",
            "description": "Save the finished briefing to the persistent "
                           "shelf so the user can read it later. Call exactly "
                           "once, at the end, with the full briefing text.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title_question": {"type": "string"},
                    "briefing_markdown": {"type": "string"},
                },
                "required": ["title_question", "briefing_markdown"],
            },
        },
    },
]


class ToolRunner:
    def __init__(self, search: Connector | None, store: BriefingStore):
        self.search = search
        self.store = store
        self.sources: list[dict] = []
        self.saved: dict | None = None

    def run(self, name: str, args: dict) -> str:
        if name == "web_search":
            return self._web_search(args)
        if name == "save_briefing":
            return self._save_briefing(args)
        return json.dumps({"error": f"unknown tool {name}"})

    def _web_search(self, args: dict) -> str:
        query = str(args.get("query", "")).strip()
        if not query:
            return json.dumps({"error": "empty query"})
        if self.search is None:
            return json.dumps({
                "error": "web search connector is not configured; answer "
                         "from your own knowledge and say that live search "
                         "was unavailable."
            })
        payload = {
            "query": query,
            "max_results": int(args.get("max_results") or 5),
            "search_depth": "basic",
        }
        try:
            resp = self.search.post("/search", payload, timeout=45.0)
        except GatewayError as e:
            return json.dumps({"error": f"search failed: {e}"})
        results = []
        for r in (resp.get("results") or [])[: payload["max_results"]]:
            item = {
                "title": r.get("title", ""),
                "url": r.get("url", ""),
                "excerpt": (r.get("content") or "")[:600],
            }
            results.append(item)
            if item["url"]:
                self.sources.append({"title": item["title"], "url": item["url"]})
        return json.dumps({"query": query, "results": results},
                          ensure_ascii=False)

    def _save_briefing(self, args: dict) -> str:
        question = str(args.get("title_question", "")).strip()
        text = str(args.get("briefing_markdown", "")).strip()
        if not text:
            return json.dumps({"error": "empty briefing"})
        self.saved = self.store.save(question, text, self.sources)
        return json.dumps({"saved": True, "id": self.saved["id"]})
