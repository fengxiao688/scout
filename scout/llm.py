"""OpenAI-compatible chat client with tool calling, on top of a Connector.

Works unchanged against:
  * the OpenRouter connector through the Sprites gateway (production),
  * any OpenAI-compatible endpoint in direct mode (local dev / tests).
"""

from __future__ import annotations

import os

from .gateway import Connector, GatewayError

DEFAULT_MODEL = "openai/gpt-4o-mini"


class LLM:
    def __init__(self, connector: Connector, model: str | None = None):
        self.connector = connector
        self.model = model or os.environ.get("SCOUT_MODEL", DEFAULT_MODEL)

    def chat(self, messages: list[dict], tools: list[dict] | None = None,
             max_tokens: int = 1200) -> dict:
        payload: dict = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        resp = self.connector.post("/v1/chat/completions", payload, timeout=90.0)
        choices = resp.get("choices") or []
        if not choices:
            raise GatewayError(f"LLM returned no choices: {str(resp)[:300]}")
        return choices[0].get("message") or {}
