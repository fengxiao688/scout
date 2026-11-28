#!/usr/bin/env python3
"""Scout's HTTP service.

Runs on a Fly.io Sprite as a service:
    sprite-env services create scout --cmd python3 --args "server.py" \
        --http-port 8080 --dir /home/sprite/scout

Endpoints:
    GET  /                  web UI (ask a question, browse the shelf)
    POST /ask               {"question": "..."} -> runs the agent, returns
                            the saved briefing + short reply
    GET  /api/briefings     briefing index (newest first)
    GET  /api/briefings/<id>
    GET  /healthz

Stdlib only -- no pip installs, so it runs identically on a fresh Sprite
and on any laptop for local development.
"""

from __future__ import annotations

import html
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from scout.core import Scout
from scout.store import BriefingStore

STORE = BriefingStore()
_scout: Scout | None = None


def get_scout() -> Scout:
    global _scout
    if _scout is None:
        _scout = Scout(store=STORE)
    return _scout


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Scout — your Sprite research butler</title>
<style>
 body{font-family:system-ui,sans-serif;max-width:760px;margin:2rem auto;padding:0 1rem;background:#0d1117;color:#e6edf3}
 h1{font-size:1.6rem} .sub{color:#8b949e}
 textarea{width:100%;height:5rem;background:#161b22;color:#e6edf3;border:1px solid #30363d;border-radius:8px;padding:.6rem}
 button{background:#7c5cd6;color:#fff;border:0;border-radius:8px;padding:.6rem 1.2rem;cursor:pointer;font-size:1rem}
 .card{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:1rem;margin:1rem 0;white-space:pre-wrap}
 a{color:#a371f7} li{margin:.3rem 0}
</style></head><body>
<h1>🔭 Scout</h1>
<p class="sub">A personal research butler living on a Fly.io Sprite.
It searches the web, writes a sourced briefing, and files it on this
Sprite's persistent disk. The Sprite holds no API keys — its brain
(OpenRouter) and its eyes (Tavily) are Sprites connectors, reached
through the gateway.</p>
<form id="f"><textarea id="q" placeholder="Ask anything worth a briefing… e.g. What changed in the latest Node.js LTS?"></textarea>
<p><button type="submit">Ask Scout</button></p></form>
<div id="out"></div>
<h2>The shelf</h2>
<ul id="shelf"></ul>
<script>
async function loadShelf(){
  const r = await fetch('/api/briefings'); const items = await r.json();
  document.getElementById('shelf').innerHTML = items.map(b =>
    `<li><a href="#" onclick="show('${b.id}');return false;">${b.question || '(untitled)'}</a>
     <span class="sub">· ${new Date(b.created_at*1000).toLocaleString()} · ${b.source_count} sources</span></li>`).join('') || '<li class="sub">No briefings yet.</li>';
}
async function show(id){
  const r = await fetch('/api/briefings/'+id); const b = await r.json();
  document.getElementById('out').innerHTML = `<div class="card"></div>`;
  document.querySelector('#out .card').textContent = b.answer;
  window.scrollTo(0,0);
}
document.getElementById('f').addEventListener('submit', async e => {
  e.preventDefault();
  const q = document.getElementById('q').value.trim(); if(!q) return;
  const out = document.getElementById('out');
  out.innerHTML = '<div class="card">Scout is researching… (searching, reading, filing)</div>';
  try {
    const r = await fetch('/ask', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({question:q})});
    const data = await r.json();
    if (data.error) throw new Error(data.error);
    out.innerHTML = '<div class="card"></div>';
    out.querySelector('.card').textContent = data.briefing.answer;
    loadShelf();
  } catch(err) {
    out.innerHTML = '<div class="card">Something went wrong: ' + err.message + '</div>';
  }
});
loadShelf();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep service logs clean
        pass

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(),
                   "application/json; charset=utf-8")

    def do_GET(self):
        if self.path == "/" or self.path.startswith("/?"):
            self._send(200, PAGE.encode(), "text/html; charset=utf-8")
        elif self.path == "/healthz":
            self._json(200, {"ok": True})
        elif self.path == "/api/briefings":
            self._json(200, STORE.list())
        elif self.path.startswith("/api/briefings/"):
            rec = STORE.get(self.path.rsplit("/", 1)[-1])
            if rec is None:
                self._json(404, {"error": "not found"})
            else:
                self._json(200, rec)
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/ask":
            self._json(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length) or b"{}")
            question = str(payload.get("question", "")).strip()
            if not question:
                self._json(400, {"error": "question is required"})
                return
            result = get_scout().ask(question)
            self._json(200, result)
        except Exception as e:  # surface config errors to the UI, don't crash
            self._json(500, {"error": str(e)})


def main() -> None:
    port = int(os.environ.get("PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"Scout listening on :{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
