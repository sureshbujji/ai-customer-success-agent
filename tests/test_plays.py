import tempfile
import unittest

from customer_success.config import Config
from customer_success.engine import Engine
from customer_success.errors import NotApprovedError, NotFoundError, ValidationError
from customer_success.models import RiskAssessment, Signals
from customer_success.plays import (
    approve_play,
    execute_play,
    recommend_plays,
    reject_play,
)
from customer_success.store import Store


class TestPlays(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.config = Config.from_env(data_dir=self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _risk(self, tier, account_id="acct-1"):
        return RiskAssessment(account_id=account_id, as_of="2026-11-20",
                              tier=tier, risk_score=50.0, contributors=[],
                              reason="test")

    def test_critical_tier_gets_discount_review(self):
        plays = recommend_plays(self._risk("critical"), None, self.store, self.config)
        types = {p.play_type for p in plays}
        self.assertIn("discount_review", types)
        self.assertIn("executive_check_in", types)
        self.assertIn("training_offer", types)
        self.assertNotIn("expansion_review", types)

    def test_low_tier_gets_expansion_only(self):
        plays = recommend_plays(self._risk("low"), None, self.store, self.config)
        types = {p.play_type for p in plays}
        self.assertEqual(types, {"qbr_schedule", "expansion_review"})

    def test_unknown_tier_gets_no_plays(self):
        plays = recommend_plays(self._risk("unknown"), None, self.store, self.config)
        self.assertEqual(plays, [])

    def test_support_swarm_skipped_when_no_tickets(self):
        sig = Signals(account_id="acct-1", as_of="2026-11-20", open_tickets=0)
        plays = recommend_plays(self._risk("critical"), sig, self.store, self.config)
        self.assertNotIn("support_swarm", {p.play_type for p in plays})

    def test_support_swarm_included_when_tickets_open(self):
        sig = Signals(account_id="acct-1", as_of="2026-11-20", open_tickets=5)
        plays = recommend_plays(self._risk("critical"), sig, self.store, self.config)
        self.assertIn("support_swarm", {p.play_type for p in plays})

    def test_recommendations_are_idempotent(self):
        first = recommend_plays(self._risk("high"), None, self.store, self.config)
        second = recommend_plays(self._risk("high"), None, self.store, self.config)
        self.assertTrue(first)
        self.assertEqual(second, [])
        self.assertEqual(len(self.store.list_plays(account_id="acct-1")), len(first))

    def test_execute_without_approval_raises(self):
        plays = recommend_plays(self._risk("critical"), None, self.store, self.config)
        with self.assertRaises(NotApprovedError):
            execute_play(self.store, plays[0].id, "tester")
        self.assertEqual(self.store.get_play(plays[0].id).status, "recommended")

    def test_approve_then_execute(self):
        plays = recommend_plays(self._risk("critical"), None, self.store, self.config)
        play = plays[0]
        approved = approve_play(self.store, play.id, "suresh")
        self.assertEqual(approved.status, "approved")
        self.assertEqual(approved.decided_by, "suresh")
        executed = execute_play(self.store, play.id, "suresh")
        self.assertEqual(executed.status, "executed")

    def test_reject_flow(self):
        plays = recommend_plays(self._risk("medium"), None, self.store, self.config)
        rejected = reject_play(self.store, plays[0].id, "suresh", reason="not now")
        self.assertEqual(rejected.status, "rejected")
        with self.assertRaises(NotApprovedError):
            execute_play(self.store, plays[0].id, "suresh")

    def test_cannot_approve_twice(self):
        plays = recommend_plays(self._risk("medium"), None, self.store, self.config)
        approve_play(self.store, plays[0].id, "suresh")
        with self.assertRaises(ValidationError):
            approve_play(self.store, plays[0].id, "suresh")

    def test_approve_unknown_play_raises(self):
        with self.assertRaises(NotFoundError):
            approve_play(self.store, "play-9999", "suresh")

    def test_approval_writes_audit_entries(self):
        plays = recommend_plays(self._risk("medium"), None, self.store, self.config)
        approve_play(self.store, plays[0].id, "suresh")
        execute_play(self.store, plays[0].id, "suresh")
        actions = [e.action for e in self.store.read_audit()]
        self.assertIn("play_recommended", actions)
        self.assertIn("play_approved", actions)
        self.assertIn("play_executed", actions)


if __name__ == "__main__":
    unittest.main()
