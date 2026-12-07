import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from customer_success.alerts import (
    acknowledge_alert,
    evaluate_alerts,
    flush_digest,
)
from customer_success.config import Config
from customer_success.demo import load_demo
from customer_success.errors import NotFoundError, ValidationError
from customer_success.models import Account, HealthSnapshot, RiskAssessment, Signals
from customer_success.store import Store


class TestAlerts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = Config.from_env(data_dir=self.tmp.name)
        self.store = Store(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _register(self, account_id="acct-1", renewal_date="2027-06-01"):
        acct = Account(id=account_id, name="Acme", plan_tier="growth",
                       arr=50000.0, start_date="2025-01-01",
                       renewal_date=renewal_date, seats_purchased=10,
                       csm_owner="Priya")
        self.store.add_account(acct)
        return acct

    def _snapshot(self, account_id, score, trend=None):
        snap = HealthSnapshot(account_id=account_id, as_of="2026-11-20",
                              score=score, breakdown={"usage": score},
                              groups_present=["usage"], status="ok", trend=trend)
        self.store.add_health_snapshot(snap)
        return snap

    def _risk(self, account_id, tier):
        risk = RiskAssessment(account_id=account_id, as_of="2026-11-20",
                              tier=tier, risk_score=90.0 if tier == "critical" else 10.0,
                              contributors=[], reason="test")
        self.store.add_risk_assessment(risk)
        return risk

    def test_critical_risk_fires_immediate_alert(self):
        self._register()
        self._snapshot("acct-1", 30.0)
        self._risk("acct-1", "critical")
        fired = evaluate_alerts(self.store, self.config)
        self.assertEqual(len(fired), 1)
        self.assertEqual(fired[0].rule, "critical_risk")
        self.assertEqual(fired[0].severity, "critical")
        self.assertEqual(fired[0].delivery, "immediate")
        self.assertEqual(fired[0].status, "fired")

    def test_low_risk_fires_nothing(self):
        self._register()
        self._snapshot("acct-1", 90.0)
        self._risk("acct-1", "low")
        self.assertEqual(evaluate_alerts(self.store, self.config), [])

    def test_health_drop_fires_below_threshold_only(self):
        self._register()
        self._snapshot("acct-1", 70.0, trend=-12.0)
        self._risk("acct-1", "medium")
        fired = evaluate_alerts(self.store, self.config)
        self.assertEqual([a.rule for a in fired], ["health_drop"])

    def test_small_health_drop_does_not_fire(self):
        self._register()
        self._snapshot("acct-1", 70.0, trend=-5.0)
        self._risk("acct-1", "medium")
        self.assertEqual(evaluate_alerts(self.store, self.config), [])

    def test_cooldown_suppresses_refire(self):
        self._register()
        self._snapshot("acct-1", 30.0)
        self._risk("acct-1", "critical")
        first = evaluate_alerts(self.store, self.config)
        second = evaluate_alerts(self.store, self.config)
        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 0)

    def test_cooldown_expires_after_window(self):
        self._register()
        self._snapshot("acct-1", 30.0)
        self._risk("acct-1", "critical")
        now = datetime.now(timezone.utc)
        evaluate_alerts(self.store, self.config, now=now)
        later = now + timedelta(hours=self.config.alert_cooldown_hours + 1)
        fired = evaluate_alerts(self.store, self.config, now=later)
        self.assertEqual(len(fired), 1)

    def test_renewal_soon_is_digest_delivery(self):
        from datetime import date
        soon = (date.today() + timedelta(days=10)).isoformat()
        self._register(renewal_date=soon)
        self._snapshot("acct-1", 80.0)
        self._risk("acct-1", "low")
        fired = evaluate_alerts(self.store, self.config)
        self.assertEqual(len(fired), 1)
        self.assertEqual(fired[0].rule, "renewal_soon")
        self.assertEqual(fired[0].delivery, "digest")

    def test_renewal_far_out_does_not_fire(self):
        from datetime import date
        far = (date.today() + timedelta(days=200)).isoformat()
        self._register(renewal_date=far)
        self._snapshot("acct-1", 80.0)
        self._risk("acct-1", "low")
        self.assertEqual(evaluate_alerts(self.store, self.config), [])

    def test_acknowledge_flow(self):
        self._register()
        self._snapshot("acct-1", 30.0)
        self._risk("acct-1", "critical")
        fired = evaluate_alerts(self.store, self.config)
        acked = acknowledge_alert(self.store, fired[0].id, "suresh")
        self.assertEqual(acked.status, "acknowledged")
        with self.assertRaises(ValidationError):
            acknowledge_alert(self.store, fired[0].id, "suresh")

    def test_acknowledge_unknown_alert_raises(self):
        with self.assertRaises(NotFoundError):
            acknowledge_alert(self.store, "alert-9999", "suresh")

    def test_flush_digest_only_digests_digest_alerts(self):
        self._register()
        self._snapshot("acct-1", 30.0)
        self._risk("acct-1", "critical")
        fired = evaluate_alerts(self.store, self.config)
        self.assertEqual(fired[0].delivery, "immediate")
        self.assertEqual(flush_digest(self.store), [])
        self.assertEqual(self.store.list_alerts(status="fired"), fired)

    def test_demo_load_fires_cascade_alerts(self):
        load_demo(self.store, self.config)
        alerts = self.store.list_alerts(status="fired")
        rules = {(a.account_id, a.rule) for a in alerts}
        self.assertIn(("acct-cascade", "critical_risk"), rules)


if __name__ == "__main__":
    unittest.main()
