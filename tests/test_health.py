import unittest

from customer_success.config import Config
from customer_success.health import (
    compute_health,
    score_billing,
    score_engagement,
    score_support,
    score_usage,
)
from customer_success.models import HealthSnapshot, Signals


def _full_signals(**overrides):
    data = dict(account_id="acct-1", as_of="2026-11-20",
                logins_per_seat_per_week=5.0, features_adopted=10, features_total=10,
                seats_used=10, open_tickets=0, sev1_open=0, sev2_open=0, csat=5.0,
                overdue_invoices=0, failed_payments=0,
                qbrs_attended=4, qbrs_total=4, champion_activity=10.0)
    data.update(overrides)
    return Signals(**data)


class TestGroupScores(unittest.TestCase):
    def test_perfect_signals_score_100(self):
        sig = _full_signals()
        self.assertEqual(score_usage(sig, 10), 100.0)
        self.assertEqual(score_support(sig), 100.0)
        self.assertEqual(score_billing(sig), 100.0)
        self.assertEqual(score_engagement(sig), 100.0)

    def test_usage_partial_signals(self):
        # Only logins present: 2.5/5 target -> 50.
        sig = Signals(account_id="a", as_of="2026-11-20",
                      logins_per_seat_per_week=2.5)
        self.assertEqual(score_usage(sig, 10), 50.0)

    def test_usage_no_signals_is_none(self):
        self.assertIsNone(score_usage(Signals(account_id="a", as_of="2026-11-20"), 10))

    def test_usage_feature_adoption(self):
        sig = Signals(account_id="a", as_of="2026-11-20",
                      features_adopted=5, features_total=10)
        self.assertEqual(score_usage(sig, 10), 50.0)

    def test_support_ticket_penalties(self):
        # 100 - 12*2 tickets - 15*1 sev1 - 8*1 sev2 = 53, no CSAT.
        sig = Signals(account_id="a", as_of="2026-11-20",
                      open_tickets=2, sev1_open=1, sev2_open=1)
        self.assertEqual(score_support(sig), 53.0)

    def test_support_csat_blends_with_tickets(self):
        # ticket score 88 (1 ticket), csat 4.0/5 = 80 -> (88+80)/2 = 84.
        sig = Signals(account_id="a", as_of="2026-11-20",
                      open_tickets=1, csat=4.0)
        self.assertEqual(score_support(sig), 84.0)

    def test_support_no_signals_is_none(self):
        self.assertIsNone(score_support(Signals(account_id="a", as_of="2026-11-20")))

    def test_billing_penalties(self):
        # 100 - 25*1 overdue - 40*1 failed = 35.
        sig = Signals(account_id="a", as_of="2026-11-20",
                      overdue_invoices=1, failed_payments=1)
        self.assertEqual(score_billing(sig), 35.0)

    def test_billing_clamps_at_zero(self):
        sig = Signals(account_id="a", as_of="2026-11-20",
                      overdue_invoices=5, failed_payments=5)
        self.assertEqual(score_billing(sig), 0.0)

    def test_billing_no_signals_is_none(self):
        self.assertIsNone(score_billing(Signals(account_id="a", as_of="2026-11-20")))

    def test_engagement_partial(self):
        # qbr 2/4 = 50, champion 5/10 = 50 -> 50.
        sig = Signals(account_id="a", as_of="2026-11-20",
                      qbrs_attended=2, qbrs_total=4, champion_activity=5.0)
        self.assertEqual(score_engagement(sig), 50.0)


class TestComputeHealth(unittest.TestCase):
    def setUp(self):
        self.config = Config.from_env(data_dir="/tmp/x")

    def test_perfect_account_scores_100(self):
        snap = compute_health(_full_signals(), 10, self.config)
        self.assertEqual(snap.score, 100.0)
        self.assertEqual(snap.status, "ok")
        self.assertEqual(set(snap.groups_present),
                         {"usage", "support", "billing", "engagement"})

    def test_hand_computed_demo_score(self):
        # Northwind numbers from the demo portfolio: 94.30.
        sig = Signals(account_id="acct-northwind", as_of="2026-11-20",
                      logins_per_seat_per_week=6.2, features_adopted=9,
                      features_total=10, seats_used=112,
                      open_tickets=1, sev1_open=0, sev2_open=0, csat=4.7,
                      overdue_invoices=0, failed_payments=0,
                      qbrs_attended=4, qbrs_total=4, champion_activity=8.5)
        snap = compute_health(sig, 120, self.config)
        self.assertAlmostEqual(snap.score, 94.30, places=2)
        self.assertAlmostEqual(snap.breakdown["usage"], 94.44, places=2)
        self.assertAlmostEqual(snap.breakdown["support"], 91.0, places=2)
        self.assertAlmostEqual(snap.breakdown["billing"], 100.0, places=2)
        self.assertAlmostEqual(snap.breakdown["engagement"], 92.5, places=2)

    def test_weights_renormalise_over_present_groups(self):
        # Only usage + billing present: weights 0.35/0.20 renormalise.
        sig = Signals(account_id="a", as_of="2026-11-20",
                      logins_per_seat_per_week=5.0, overdue_invoices=0,
                      failed_payments=0)
        snap = compute_health(sig, 10, self.config)
        self.assertEqual(snap.score, 100.0)
        self.assertEqual(set(snap.groups_present), {"usage", "billing"})

    def test_insufficient_data_when_too_few_groups(self):
        sig = Signals(account_id="a", as_of="2026-11-20",
                      logins_per_seat_per_week=4.0)
        snap = compute_health(sig, 10, self.config)
        self.assertIsNone(snap.score)
        self.assertEqual(snap.status, "insufficient_data")
        self.assertEqual(snap.groups_present, ["usage"])

    def test_trend_computed_against_previous(self):
        prev = HealthSnapshot(account_id="a", as_of="2026-11-01", score=80.0,
                              breakdown={}, groups_present=[], status="ok")
        snap = compute_health(_full_signals(), 10, self.config, previous=prev)
        self.assertEqual(snap.trend, 20.0)

    def test_no_trend_without_previous_score(self):
        prev = HealthSnapshot(account_id="a", as_of="2026-11-01", score=None,
                              breakdown={}, groups_present=[], status="insufficient_data")
        snap = compute_health(_full_signals(), 10, self.config, previous=prev)
        self.assertIsNone(snap.trend)

    def test_custom_weights_change_score(self):
        cfg = Config.from_env(data_dir="/tmp/x", weight_usage=0.9, weight_support=0.05,
                              weight_billing=0.025, weight_engagement=0.025)
        sig = _full_signals(logins_per_seat_per_week=1.0, features_adopted=2,
                            seats_used=2, csat=5.0)
        snap_default = compute_health(sig, 10, self.config)
        snap_custom = compute_health(sig, 10, cfg)
        self.assertLess(snap_custom.score, snap_default.score)


if __name__ == "__main__":
    unittest.main()
