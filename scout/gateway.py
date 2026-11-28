"""Sprites gateway client.

How connectors work (https://fly.io/docs/sprites/concepts/connectors/):
  * A connector stores a provider credential once, in your Fly.io org.
  * A Sprite calls  https://api.sprites.dev/v1/gateway/<provider>/<connection_id>/<path>
    with NO Authorization header -- the gateway identifies the calling Sprite
    from Fly.io's request signature, checks the connector's access policy,
    and forwards the request with the stored credential attached.
  * The connector detail page in the dashboard shows the exact gateway URL,
    so production config is just "paste that URL into an env var".
  * Agents can also discover connectors via the gateway list endpoint
    (GET /v1/gateway/list), whose entries carry `gateway_base_url`.

This module supports three modes, in priority order:
  1. Explicit gateway base URL from env (the dashboard copy-paste path).
  2. Discovery via the gateway list endpoint, matching by provider/name.
  3. Direct mode (local development only): a plain base URL + API key,
     used by the test-suite's mock gateway and for running off-Sprite.

Gateway calls only work from inside a running Sprite (the gateway returns
401 otherwise); modes 1-2 are therefore exercised in tests through a mock
gateway that reproduces the documented request/response shapes.
"""

from __future__ import annotations

import json
import os
import urllib.request
import urllib.error

DEFAULT_GATEWAY_BASE = "https://api.sprites.dev"


class GatewayError(RuntimeError):
    pass


def _http_json(method: str, url: str, payload: dict | None = None,
               headers: dict | None = None, timeout: float = 60.0) -> dict:
    data = None
    hdrs = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8")[:500]
        except Exception:
            pass
        raise GatewayError(f"{method} {url} -> HTTP {e.code}: {detail}") from e
    except urllib.error.URLError as e:
        raise GatewayError(f"{method} {url} -> {e.reason}") from e
    if not body:
        return {}
    try:
        return json.loads(body)
    except json.JSONDecodeError as e:
        raise GatewayError(f"{method} {url} -> non-JSON response") from e


def list_connectors(gateway_base: str | None = None) -> list[dict]:
    """GET /v1/gateway/list -- connectors this Sprite may use.

    Returns the list of connection entries. The documented response fields
    per entry include provider/name plus `gateway_base_url` (and a
    `usage_snippet`); not-yet-configured providers carry a `setup_url`
    instead and are filtered out by `find_connector`.
    """
    base = (gateway_base or os.environ.get("SPRITES_GATEWAY_BASE")
            or DEFAULT_GATEWAY_BASE).rstrip("/")
    data = _http_json("GET", f"{base}/v1/gateway/list")
    if isinstance(data, list):
        return data
    for key in ("connections", "connectors", "items", "data"):
        if isinstance(data.get(key), list):
            return data[key]
    return []


def find_connector(provider: str, gateway_base: str | None = None,
                   name_hint: str | None = None) -> str | None:
    """Return the gateway_base_url for a connected provider, or None."""
    try:
        entries = list_connectors(gateway_base)
    except GatewayError:
        return None
    fallback = None
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        url = entry.get("gateway_base_url") or entry.get("gateway_url")
        if not url:
            continue  # not set up yet (only a setup_url)
        prov = str(entry.get("provider", "")).lower()
        name = str(entry.get("name", "")).lower()
        if prov == provider.lower():
            if name_hint and name_hint.lower() in name:
                return url
            fallback = fallback or url
        elif name_hint and name_hint.lower() in name:
            fallback = fallback or url
    return fallback


class Connector:
    """A callable connector: a gateway base URL plus an optional direct-mode
    API key (local development only -- on a real Sprite the key stays in the
    connector and is never present here)."""

    def __init__(self, base_url: str, api_key: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key

    def post(self, path: str, payload: dict, timeout: float = 60.0) -> dict:
        url = self.base_url + "/" + path.lstrip("/")
        headers = {}
        if self.api_key:  # direct/local mode only; gateway mode sends none
            headers["Authorization"] = f"Bearer {self.api_key}"
        return _http_json("POST", url, payload, headers=headers, timeout=timeout)


def resolve_llm_connector() -> Connector:
    """OpenRouter (the LLM brain) via, in order:
    SCOUT_LLM_GATEWAY_URL env > gateway discovery > LLM_BASE_URL direct mode.
    """
    explicit = os.environ.get("SCOUT_LLM_GATEWAY_URL")
    if explicit:
        return Connector(explicit)
    discovered = find_connector("openrouter", name_hint="openrouter")
    if discovered:
        return Connector(discovered)
    base = os.environ.get("LLM_BASE_URL")
    if base:
        return Connector(base, api_key=os.environ.get("LLM_API_KEY"))
    raise GatewayError(
        "No LLM connector configured. On a Sprite: enable the OpenRouter "
        "connector, grant this Sprite access, and set SCOUT_LLM_GATEWAY_URL "
        "to the gateway URL from the connector detail page. Locally: set "
        "LLM_BASE_URL/LLM_API_KEY."
    )


def resolve_search_connector() -> Connector | None:
    """Tavily (web search) via the gateway; None when not configured, in
    which case the agent degrades gracefully instead of failing."""
    explicit = os.environ.get("SCOUT_SEARCH_GATEWAY_URL")
    if explicit:
        return Connector(explicit)
    discovered = find_connector("tavily", name_hint="tavily")
    if discovered:
        return Connector(discovered)
    key = os.environ.get("TAVILY_API_KEY")
    if key:  # local development only
        return Connector("https://api.tavily.com", api_key=key)
    return None
