import json
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer

from customer_success.api import make_handler
from customer_success.config import Config
from customer_success.demo import load_demo
from customer_success.engine import Engine
from customer_success.store import Store


class TestApi(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = Config.from_env(data_dir=self.tmp.name)
        self.store = Store(self.tmp.name)
        self.engine = Engine(self.store, self.config)
        load_demo(self.store, self.config)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.engine))
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def _get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}") as resp:
            return resp.status, resp.read()

    def _post(self, path, payload=None):
        data = json.dumps(payload or {}).encode()
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", data=data,
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read())

    def test_console_html_served(self):
        status, body = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"Customer Success Console", body)
        self.assertIn(b"Meridian Cloud", body)

    def test_accounts_endpoint(self):
        status, body = self._get("/api/accounts")
        self.assertEqual(status, 200)
        accounts = json.loads(body)
        self.assertEqual(len(accounts), 4)
        cascade = next(a for a in accounts if a["id"] == "acct-cascade")
        self.assertEqual(cascade["risk_tier"], "critical")
        self.assertAlmostEqual(cascade["health"], 16.83, places=2)

    def test_single_account_endpoint(self):
        status, body = self._get("/api/accounts/acct-northwind")
        account = json.loads(body)
        self.assertEqual(account["name"], "Northwind Retail Group")
        self.assertEqual(account["risk_tier"], "low")

    def test_unknown_account_returns_error(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/accounts/ghost")
        self.assertEqual(ctx.exception.code, 400)

    def test_at_risk_endpoint_sorted(self):
        status, body = self._get("/api/at-risk")
        rows = json.loads(body)
        self.assertEqual([r["tier"] for r in rows], ["critical", "high"])

    def test_portfolio_endpoint(self):
        status, body = self._get("/api/portfolio")
        rollup = json.loads(body)
        self.assertEqual(rollup["total_arr"], 402000.0)
        self.assertAlmostEqual(rollup["total_arr_at_risk"], 114900.0, places=2)

    def test_brief_endpoint_is_markdown(self):
        status, body = self._get("/api/brief/acct-cascade")
        self.assertEqual(status, 200)
        self.assertIn(b"# QBR Brief", body)
        self.assertIn(b"Cascade Analytics", body)

    def test_play_approve_execute_flow_over_http(self):
        _, body = self._get("/api/plays?status=recommended")
        plays = json.loads(body)
        play_id = next(p["id"] for p in plays if p["account_id"] == "acct-cascade")
        status, approved = self._post(f"/api/plays/{play_id}/approve",
                                      {"actor": "tester"})
        self.assertEqual(status, 200)
        self.assertEqual(approved["status"], "approved")
        status, executed = self._post(f"/api/plays/{play_id}/execute",
                                      {"actor": "tester"})
        self.assertEqual(executed["status"], "executed")

    def test_play_execute_without_approval_rejected(self):
        _, body = self._get("/api/plays?status=recommended")
        play_id = json.loads(body)[0]["id"]
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post(f"/api/plays/{play_id}/execute", {"actor": "tester"})
        self.assertEqual(ctx.exception.code, 400)

    def test_alerts_and_digest_endpoints(self):
        status, body = self._get("/api/alerts?status=fired")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body))
        status, result = self._post("/api/digest", {"actor": "tester"})
        self.assertGreaterEqual(result["digested"], 0)

    def test_refresh_endpoint(self):
        status, result = self._post("/api/refresh", {"actor": "tester"})
        self.assertEqual(status, 200)
        self.assertEqual(result["accounts_scored"], 4)

    def test_audit_endpoint(self):
        status, body = self._get("/api/audit?limit=5")
        entries = json.loads(body)
        self.assertEqual(len(entries), 5)
        self.assertTrue(all("action" in e for e in entries))

    def test_unknown_route_404(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/nope")
        self.assertEqual(ctx.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
