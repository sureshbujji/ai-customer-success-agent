import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from customer_success.cli import main


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["--data-dir", self.data_dir, *argv])
        return code, out.getvalue()

    def test_demo_then_health(self):
        code, out = self._run("demo")
        self.assertEqual(code, 0)
        self.assertIn("demo portfolio loaded", out)
        self.assertIn("acct-cascade", out)
        code, out = self._run("health", "acct-cascade")
        self.assertEqual(code, 0)
        self.assertIn("risk: critical", out)
        self.assertIn("driver:", out)

    def test_register_and_ingest(self):
        code, out = self._run(
            "register", "acct-9", "Test Co", "--plan", "growth", "--arr", "30000",
            "--start", "2026-01-01", "--renewal", "2027-01-01", "--seats", "10",
            "--csm", "Priya", "--contact", "Dana:d@t.example:VP:champion")
        self.assertEqual(code, 0)
        self.assertIn("registered acct-9", out)
        signals = {"account_id": "acct-9", "as_of": "2026-11-20",
                   "logins_per_seat_per_week": 5.0, "features_adopted": 8,
                   "features_total": 10, "seats_used": 9,
                   "open_tickets": 0, "csat": 4.5,
                   "overdue_invoices": 0, "failed_payments": 0,
                   "qbrs_attended": 4, "qbrs_total": 4, "champion_activity": 8.0}
        path = Path(self.data_dir, "signals.json")
        path.write_text(json.dumps(signals))
        code, out = self._run("ingest", str(path))
        self.assertEqual(code, 0)
        code, out = self._run("health", "acct-9")
        self.assertIn("risk: low", out)

    def test_renewals_and_risk_commands(self):
        self._run("demo")
        code, out = self._run("renewals")
        self.assertEqual(code, 0)
        self.assertIn("ARR at risk $114,900", out)
        code, out = self._run("risk")
        self.assertEqual(code, 0)
        self.assertIn("acct-cascade", out)
        self.assertIn("critical", out)

    def test_plays_approve_execute_via_cli(self):
        self._run("demo")
        code, out = self._run("plays", "list", "--account", "acct-cascade")
        self.assertEqual(code, 0)
        play_id = out.split()[0]
        # Execute before approval must fail.
        code, out = self._run("plays", "execute", play_id)
        self.assertEqual(code, 1)
        code, out = self._run("plays", "approve", play_id)
        self.assertEqual(code, 0)
        self.assertIn("approved", out)
        code, out = self._run("plays", "execute", play_id)
        self.assertEqual(code, 0)
        self.assertIn("executed", out)

    def test_brief_and_audit_commands(self):
        self._run("demo")
        code, out = self._run("brief", "acct-harbor")
        self.assertEqual(code, 0)
        self.assertIn("Harbor Logistics", out)
        code, out = self._run("audit", "--limit", "3")
        self.assertEqual(code, 0)
        self.assertIn("account_scored", out)

    def test_alerts_commands(self):
        self._run("demo")
        code, out = self._run("alerts", "list")
        self.assertEqual(code, 0)
        self.assertIn("critical_risk", out)
        code, out = self._run("alerts", "evaluate")
        self.assertEqual(code, 0)
        self.assertIn("0 alert(s) fired", out)  # cooldowns from demo load

    def test_missing_data_dir_errors(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["demo"])  # no --data-dir and no env var
        self.assertEqual(code, 2)

    def test_health_unknown_account_errors(self):
        code, out = self._run("health", "ghost")
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
