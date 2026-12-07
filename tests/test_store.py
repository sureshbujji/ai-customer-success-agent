import json
import tempfile
import unittest
from pathlib import Path

from customer_success.errors import NotFoundError
from customer_success.models import Account, AuditEntry, Play, Signals
from customer_success.store import Store


def _account(account_id="acct-1"):
    return Account(id=account_id, name="Acme", plan_tier="growth", arr=50000.0,
                   start_date="2025-01-01", renewal_date="2027-01-01",
                   seats_purchased=10, csm_owner="Priya")


class TestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_and_get_account(self):
        self.store.add_account(_account())
        self.assertEqual(self.store.get_account("acct-1").name, "Acme")

    def test_get_missing_account_raises(self):
        with self.assertRaises(NotFoundError):
            self.store.get_account("nope")

    def test_state_persists_across_instances(self):
        self.store.add_account(_account())
        reopened = Store(self.tmp.name)
        self.assertEqual(reopened.get_account("acct-1").arr, 50000.0)

    def test_state_file_is_valid_json(self):
        self.store.add_account(_account())
        data = json.loads(Path(self.tmp.name, "state.json").read_text())
        self.assertIn("acct-1", data["accounts"])

    def test_signals_sorted_by_date(self):
        self.store.add_account(_account())
        self.store.add_signals(Signals(account_id="acct-1", as_of="2026-11-20",
                                       logins_per_seat_per_week=3.0))
        self.store.add_signals(Signals(account_id="acct-1", as_of="2026-11-01",
                                       logins_per_seat_per_week=2.0))
        latest = self.store.latest_signals("acct-1")
        self.assertEqual(latest.as_of, "2026-11-20")
        self.assertEqual(len(self.store.signals_history("acct-1")), 2)

    def test_signals_for_unknown_account_raise(self):
        with self.assertRaises(NotFoundError):
            self.store.add_signals(Signals(account_id="ghost", as_of="2026-11-20"))

    def test_latest_signals_none_when_empty(self):
        self.assertIsNone(self.store.latest_signals("acct-1"))

    def test_play_crud(self):
        play = Play(id="play-0001", account_id="acct-1", play_type="training_offer",
                    title="T", description="d", tier_trigger="high")
        self.store.add_play(play)
        self.assertEqual(self.store.get_play("play-0001").title, "T")
        play.status = "approved"
        self.store.update_play(play)
        self.assertEqual(self.store.get_play("play-0001").status, "approved")
        self.assertEqual(len(self.store.list_plays(status="approved")), 1)
        self.assertEqual(len(self.store.list_plays(account_id="other")), 0)
        with self.assertRaises(NotFoundError):
            self.store.get_play("play-9999")

    def test_play_ids_increment(self):
        self.assertNotEqual(self.store.next_play_id(), self.store.next_play_id())

    def test_alert_cooldown_round_trip(self):
        self.assertIsNone(self.store.last_alert_fired("critical_risk", "acct-1"))
        self.store.record_alert_fired("critical_risk", "acct-1", "2026-11-20T00:00:00+00:00")
        self.assertEqual(self.store.last_alert_fired("critical_risk", "acct-1"),
                         "2026-11-20T00:00:00+00:00")

    def test_clear_cooldowns_all_and_selective(self):
        self.store.record_alert_fired("critical_risk", "acct-1", "2026-11-20T00:00:00+00:00")
        self.store.record_alert_fired("health_drop", "acct-1", "2026-11-20T00:00:00+00:00")
        self.store.record_alert_fired("critical_risk", "acct-2", "2026-11-20T00:00:00+00:00")
        self.store.clear_cooldowns(rule="critical_risk")
        self.assertIsNone(self.store.last_alert_fired("critical_risk", "acct-1"))
        self.assertIsNone(self.store.last_alert_fired("critical_risk", "acct-2"))
        self.assertIsNotNone(self.store.last_alert_fired("health_drop", "acct-1"))
        self.store.clear_cooldowns()
        self.assertIsNone(self.store.last_alert_fired("health_drop", "acct-1"))

    def test_audit_log_append_only_and_ordered(self):
        self.store.append_audit("cli", "account_registered", "account", "acct-1")
        self.store.append_audit("cli", "play_approved", "play", "play-0001")
        entries = self.store.read_audit()
        self.assertEqual([e.seq for e in entries], [1, 2])
        self.assertEqual(entries[0].action, "account_registered")
        # The log file itself is plain JSONL.
        lines = Path(self.tmp.name, "audit.jsonl").read_text().strip().split("\n")
        self.assertEqual(len(lines), 2)
        self.assertEqual(json.loads(lines[0])["seq"], 1)

    def test_audit_limit(self):
        for i in range(5):
            self.store.append_audit("cli", f"action-{i}", "account", "acct-1")
        self.assertEqual(len(self.store.read_audit(limit=2)), 2)
        self.assertEqual(self.store.read_audit(limit=2)[-1].seq, 5)


if __name__ == "__main__":
    unittest.main()
