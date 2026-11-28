"""A mock Sprites gateway for local tests.

Reproduces the documented gateway shapes (fly.io/docs/sprites/concepts/
connectors):
  GET  /v1/gateway/list
       -> entries with provider, name, gateway_base_url
  POST /v1/gateway/openrouter/<connection_id>/chat/completions
       -> a scripted stand-in LLM: 1st call asks for web_search, 2nd asks
          for save_briefing (citing the URL the search returned), 3rd
          returns the final reply.
  POST /v1/gateway/tavily/<connection_id>/search
       -> canned Tavily-style results.

No real credentials are involved anywhere; the point is to prove Scout's
gateway client, tool loop and persistence end to end.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MOCK_SOURCE_URL = "https://example.com/mock-source"


def _chat_reply(message: dict) -> dict:
    return {"choices": [{"message": message}]}


def _tool_call(call_id: str, name: str, args: dict) -> dict:
    return _chat_reply({
        "role": "assistant",
        "content": None,
        "tool_calls": [{
            "id": call_id,
            "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)},
        }],
    })


class MockGatewayHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/v1/gateway/list":
            base = f"http://127.0.0.1:{self.server.server_port}"
            self._send_json([
                {
                    "provider": "openrouter",
                    "name": "openrouter (managed)",
                    "gateway_base_url": f"{base}/v1/gateway/openrouter/conn-llm",
                },
                {
                    "provider": "tavily",
                    "name": "tavily",
                    "gateway_base_url": f"{base}/v1/gateway/tavily/conn-search",
                },
                {
                    "provider": "github",
                    "name": "github",
                    "setup_url": "https://example.com/setup/github",
                },
            ])
        else:
            self._send_json({"error": "not found"}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            payload = {}

        if self.path.endswith("/chat/completions"):
            messages = payload.get("messages") or []
            called = []
            user_question = ""
            search_urls = []
            for m in messages:
                if m.get("role") == "user" and not user_question:
                    user_question = m.get("content") or ""
                for tc in (m.get("tool_calls") or []):
                    called.append((tc.get("function") or {}).get("name"))
                if m.get("role") == "tool":
                    try:
                        data = json.loads(m.get("content") or "{}")
                    except json.JSONDecodeError:
                        data = {}
                    for r in data.get("results") or []:
                        if r.get("url"):
                            search_urls.append(r["url"])
            if "save_briefing" in called:
                self._send_json(_chat_reply({
                    "role": "assistant",
                    "content": "Done — your briefing is on the shelf.",
                }))
            elif any(m.get("role") == "tool" for m in messages):
                url = search_urls[0] if search_urls else MOCK_SOURCE_URL
                briefing = (
                    f"# Briefing: {user_question}\n\n"
                    "TL;DR: Mock finding, end to end.\n\n"
                    "- The agent searched, read, and filed this.\n\n"
                    f"## Sources\n- {url}\n"
                )
                self._send_json(_tool_call("call_2", "save_briefing", {
                    "title_question": user_question,
                    "briefing_markdown": briefing,
                }))
            else:
                self._send_json(_tool_call("call_1", "web_search", {
                    "query": user_question, "max_results": 3,
                }))
            return

        if self.path.endswith("/search"):
            self._send_json({
                "query": payload.get("query", ""),
                "results": [{
                    "title": "Mock Result",
                    "url": MOCK_SOURCE_URL,
                    "content": "A canned excerpt about the topic.",
                }],
            })
            return

        self._send_json({"error": "not found"}, 404)


def start_mock_gateway() -> tuple[ThreadingHTTPServer, str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), MockGatewayHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_port}"
