"""Scout's agent loop: a small, explicit tool-calling loop.

Scout is a personal research butler that lives on a Fly.io Sprite. You ask a
question; it searches the web (Tavily connector), reasons with an LLM
(OpenRouter connector), writes a sourced briefing, and files it on the
Sprite's persistent disk so your shelf of briefings survives sleep, wake and
restarts. The Sprite itself holds no API keys -- both providers are reached
through the Sprites gateway.
"""

from __future__ import annotations

import json

from .gateway import resolve_llm_connector, resolve_search_connector
from .llm import LLM
from .store import BriefingStore
from .tools import TOOL_SCHEMAS, ToolRunner

SYSTEM_PROMPT = """You are Scout, a personal research butler living on a Fly.io Sprite.

For every question:
1. If the answer could depend on current facts, call web_search first
   (one or two focused queries).
2. Write a briefing in Markdown: a one-line TL;DR, the key findings as
   bullets, and a "Sources" list with the URLs you actually used.
3. Call save_briefing exactly once with the full briefing, then reply to the
   user with a two-sentence summary and the briefing's gist.

Be accurate over impressive: if search results are thin or conflicting, say
so in the briefing. Never invent URLs -- only cite URLs returned by
web_search."""

MAX_STEPS = 8


class Scout:
    def __init__(self, store: BriefingStore | None = None):
        self.store = store or BriefingStore()
        self.llm = LLM(resolve_llm_connector())
        self.search = resolve_search_connector()

    def ask(self, question: str) -> dict:
        runner = ToolRunner(self.search, self.store)
        messages: list[dict] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question},
        ]
        final_text = ""
        for _ in range(MAX_STEPS):
            msg = self.llm.chat(messages, tools=TOOL_SCHEMAS)
            tool_calls = msg.get("tool_calls") or []
            if not tool_calls:
                final_text = msg.get("content") or ""
                break
            messages.append({
                "role": "assistant",
                "content": msg.get("content"),
                "tool_calls": tool_calls,
            })
            for call in tool_calls:
                fn = (call.get("function") or {})
                name = fn.get("name", "")
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                result = runner.run(name, args)
                messages.append({
                    "role": "tool",
                    "tool_call_id": call.get("id", ""),
                    "content": result,
                })
        if runner.saved is None:
            # The model answered without filing a briefing; file its final
            # text so nothing the user asked about is lost.
            text = final_text or "Scout could not complete this briefing."
            runner.saved = self.store.save(question, text, runner.sources)
        return {
            "briefing": runner.saved,
            "reply": final_text,
            "sources": runner.sources,
        }
