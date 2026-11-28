import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from mock_gateway import MOCK_SOURCE_URL, start_mock_gateway  # noqa: E402

from scout.core import Scout  # noqa: E402
from scout.gateway import Connector, find_connector, list_connectors  # noqa: E402
from scout.store import BriefingStore  # noqa: E402


class GatewayDiscoveryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server, cls.base = start_mock_gateway()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def test_list_connectors_shape(self):
        entries = list_connectors(self.base)
        providers = {e.get("provider") for e in entries}
        self.assertIn("openrouter", providers)
        self.assertIn("tavily", providers)

    def test_find_connector_skips_unconfigured(self):
        url = find_connector("openrouter", gateway_base=self.base)
        self.assertTrue(url and url.endswith("/v1/gateway/openrouter/conn-llm"))
        # github only has a setup_url in the mock list -> not usable
        self.assertIsNone(find_connector("github", gateway_base=self.base))

    def test_connector_post_search(self):
        conn = Connector(f"{self.base}/v1/gateway/tavily/conn-search")
        resp = conn.post("/search", {"query": "sprites", "max_results": 3})
        self.assertEqual(resp["results"][0]["url"], MOCK_SOURCE_URL)


class AgentEndToEndTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server, cls.base = start_mock_gateway()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def test_ask_produces_saved_sourced_briefing(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["SCOUT_LLM_GATEWAY_URL"] = \
                f"{self.base}/v1/gateway/openrouter/conn-llm"
            os.environ["SCOUT_SEARCH_GATEWAY_URL"] = \
                f"{self.base}/v1/gateway/tavily/conn-search"
            try:
                scout = Scout(store=BriefingStore(tmp))
                result = scout.ask("What is a Fly.io Sprite?")
            finally:
                del os.environ["SCOUT_LLM_GATEWAY_URL"]
                del os.environ["SCOUT_SEARCH_GATEWAY_URL"]
            briefing = result["briefing"]
            self.assertEqual(briefing["question"], "What is a Fly.io Sprite?")
            self.assertIn(MOCK_SOURCE_URL, briefing["answer"])
            self.assertEqual(result["sources"][0]["url"], MOCK_SOURCE_URL)
            self.assertIn("shelf", result["reply"])
            # and it really persisted
            store = BriefingStore(tmp)
            self.assertEqual(store.get(briefing["id"])["id"], briefing["id"])
            self.assertEqual(len(store.list()), 1)


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gateway, cls.gbase = start_mock_gateway()
        os.environ["SCOUT_LLM_GATEWAY_URL"] = \
            f"{cls.gbase}/v1/gateway/openrouter/conn-llm"
        os.environ["SCOUT_SEARCH_GATEWAY_URL"] = \
            f"{cls.gbase}/v1/gateway/tavily/conn-search"
        cls.tmp = tempfile.TemporaryDirectory()
        os.environ["SCOUT_DATA_DIR"] = cls.tmp.name
        import importlib
        import server as server_module
        importlib.reload(server_module)
        cls.module = server_module
        from http.server import ThreadingHTTPServer
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server_module.Handler)
        import threading
        cls.thread = threading.Thread(target=cls.httpd.serve_forever,
                                      daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.httpd.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.gateway.shutdown()
        cls.tmp.cleanup()
        del os.environ["SCOUT_LLM_GATEWAY_URL"]
        del os.environ["SCOUT_SEARCH_GATEWAY_URL"]
        del os.environ["SCOUT_DATA_DIR"]

    def _req(self, method, path, payload=None):
        import json as _json
        import urllib.request
        data = _json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(self.url + path, data=data,
                                     method=method,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, resp.read().decode()

    def test_healthz_and_homepage(self):
        status, body = self._req("GET", "/healthz")
        self.assertEqual(status, 200)
        status, body = self._req("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("Scout", body)

    def test_ask_flow_over_http(self):
        status, body = self._req("POST", "/ask",
                                 {"question": "Best way to run an agent?"})
        self.assertEqual(status, 200)
        import json as _json
        data = _json.loads(body)
        self.assertIn(MOCK_SOURCE_URL, data["briefing"]["answer"])
        status, body = self._req("GET", "/api/briefings")
        self.assertEqual(len(_json.loads(body)), 1)


if __name__ == "__main__":
    unittest.main()
