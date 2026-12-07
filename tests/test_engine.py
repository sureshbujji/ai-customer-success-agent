import tempfile
import unittest

from customer_success.config import Config
from customer_success.demo import load_demo
from customer_success.engine import Engine
from customer_success.models import Account, Signals
from customer_success.store import Store


class TestEngine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = Config.from_env(data_dir=self.tmp.name)
        self.store = Store(self.tmp.name)
        self.engine = Engine(self.store, self.config)

    def tearDown(self):
        self.tmp.cleanup()

    def _healthy_account(self):
        acct = Account(id="acct-1", name="Acme", plan_tier="growth",
                       arr=60000.0, start_date="2025-01-01",
                       renewal_date="2027-01-01", seats_purchased=10,
                       csm_owner="Priya")
        self.engine.register_account(acct, actor="test")
        sig = Signals(account_id="acct-1", as_of="2026-11-20",
                      logins_per_seat_per_week=5.0, features_adopted=9,
                      features_total=10, seats_used=9,
                      open_tickets=0, csat=4.5,
                      overdue_invoices=0, failed_payments=0,
                      qbrs_attended=4, qbrs_total=4, champion_activity=8.0)
        self.engine.ingest_signals(sig, actor="test")
        return acct

    def test_register_and_score_end_to_end(self):
        self._healthy_account()
        result = self.engine.score_account("acct-1", actor="test")
        self.assertGreater(result["health"].score, 80)
        self.assertEqual(result["risk"].tier, "low")
        # low tier 0.95, no champion -0.10, full QBR attendance +0.05 = 0.90.
        self.assertAlmostEqual(result["forecast"].likelihood, 0.90)
        self.assertEqual(self.store.latest_health("acct-1").score,
                         result["health"].score)

    def test_score_without_signals_raises(self):
        acct = Account(id="acct-1", name="Acme", plan_tier="growth",
                       arr=60000.0, start_date="2025-01-01",
                       renewal_date="2027-01-01", seats_purchased=10,
                       csm_owner="Priya")
        self.engine.register_account(acct)
        with self.assertRaises(ValueError):
            self.engine.score_account("acct-1")

    def test_refresh_all_scores_every_signalled_account(self):
        self._healthy_account()
        acct2 = Account(id="acct-2", name="Beta", plan_tier="starter",
                        arr=12000.0, start_date="2026-01-01",
                        renewal_date="2027-01-01", seats_purchased=5,
                        csm_owner="Marcus")
        self.engine.register_account(acct2)  # no signals: skipped
        result = self.engine.refresh_all(actor="test")
        self.assertIn("acct-1", result["accounts"])
        self.assertNotIn("acct-2", result["accounts"])

    def test_at_risk_accounts_sorted_worst_first(self):
        load_demo(self.store, self.config)
        at_risk = self.engine.at_risk_accounts()
        tiers = [r["risk"].tier for r in at_risk]
        self.assertEqual(tiers, ["critical", "high"])
        self.assertEqual(at_risk[0]["account"].id, "acct-cascade")
        self.assertEqual(at_risk[1]["account"].id, "acct-harbor")

    def test_portfolio_rollup_from_demo(self):
        load_demo(self.store, self.config)
        rollup = self.engine.portfolio()
        self.assertEqual(rollup["accounts"], 4)
        self.assertEqual(rollup["total_arr"], 402000.0)
        self.assertAlmostEqual(rollup["total_arr_at_risk"], 114900.0, places=2)

    def test_scoring_writes_audit_entries(self):
        self._healthy_account()
        self.engine.score_account("acct-1", actor="test")
        actions = [e.action for e in self.store.read_audit()]
        self.assertIn("account_registered", actions)
        self.assertIn("signals_ingested", actions)
        self.assertIn("account_scored", actions)

    def test_second_observation_updates_trend(self):
        self._healthy_account()
        first = self.engine.score_account("acct-1")["health"]
        degraded = Signals(account_id="acct-1", as_of="2026-11-21",
                           logins_per_seat_per_week=1.0, features_adopted=2,
                           features_total=10, seats_used=3,
                           open_tickets=6, csat=2.0,
                           overdue_invoices=1, failed_payments=1,
                           qbrs_attended=1, qbrs_total=4, champion_activity=2.0)
        self.engine.ingest_signals(degraded)
        second = self.engine.score_account("acct-1")["health"]
        self.assertLess(second.score, first.score)
        self.assertAlmostEqual(second.trend, second.score - first.score, places=2)


if __name__ == "__main__":
    unittest.main()
