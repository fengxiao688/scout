# 🔭 Scout — a research butler that lives on a Sprite

*A Hacksgiving 2026 entry (Fly.io).*

Ask Scout a question and it goes off, searches the web, reads what it finds,
writes you a short **sourced briefing**, and files it on a shelf that lives on
the Sprite's persistent disk. Come back tomorrow — after the Sprite has slept,
woken, and restarted — and your briefings are still there. That's the point of
a personal agent on a Sprite: it's a computer that's *yours*, that keeps
things, and that's awake exactly when you knock.

## Hacksgiving checklist

- **Runs on a Sprite.** A dependency-free Python service registered with
  `sprite-env services create scout --http-port 8080`, so the Sprite sleeps
  for free when idle and wakes on the next request. Briefings live as JSON
  files on the Sprite's persistent disk.
- **Uses Sprites connectors — two of them.** Scout holds **no API keys at
  all**:
  - Its *brain* is the **OpenRouter connector** (the managed one — enabled in
    one click, no OpenRouter account, usage billed to the Sprites plan).
  - Its *eyes* are the **Tavily connector** for web search.
  Both are called through the Sprites gateway
  (`https://api.sprites.dev/v1/gateway/<provider>/<connection_id>/<path>`)
  with no `Authorization` header — the gateway identifies the Sprite by its
  Fly.io request signature and attaches the stored credential. Access
  policies grant only Sprites named `scout-*`.
- **Built during Hacksgiving week**, with AI tools, as the rules allow.

## How it works

A small, explicit tool-calling loop (OpenAI-compatible chat completions, at
most 8 steps per question):

| Tool | What it does |
| --- | --- |
| `web_search` | Tavily search through the gateway; returns titles, URLs, excerpts, and records sources |
| `save_briefing` | Writes the finished briefing (TL;DR + findings + sources) to the persistent shelf |

Endpoints: `GET /` (the butler's front room), `POST /ask {"question": "…"}`,
`GET /api/briefings`, `GET /api/briefings/<id>`, `GET /healthz`.

If the search connector isn't configured, Scout says so and answers from its
own knowledge instead of failing — graceful degradation over drama.

## Run it

```bash
# Tests (no Fly.io account needed — a mock gateway reproduces the
# documented gateway shapes and plays a scripted LLM):
python3 tests/run_tests.py

# Locally, against any OpenAI-compatible endpoint:
LLM_BASE_URL=https://openrouter.ai/api/v1 LLM_API_KEY=sk-... \
TAVILY_API_KEY=tvly-... python3 server.py   # http://localhost:8080

# On a Sprite (after enabling the two connectors and copying their
# gateway URLs from the dashboard detail pages):
SCOUT_LLM_GATEWAY_URL=https://api.sprites.dev/v1/gateway/openrouter/<id> \
SCOUT_SEARCH_GATEWAY_URL=https://api.sprites.dev/v1/gateway/tavily/<id> \
./deploy/deploy.sh scout-1
```

## Layout

- `server.py` — the HTTP service + web UI (stdlib only)
- `scout/gateway.py` — connector resolution: explicit gateway URL →
  `GET /v1/gateway/list` discovery → direct mode (local only)
- `scout/llm.py` — OpenAI-compatible chat client with tool calling
- `scout/tools.py` — `web_search` (Tavily via gateway) + `save_briefing`
- `scout/core.py` — the agent loop and Scout's system prompt
- `scout/store.py` — the persistent briefing shelf
- `tests/` — mock Sprites gateway + end-to-end tests (6 passing)
- `TEST-EVIDENCE.txt` — a captured live run against the mock gateway
