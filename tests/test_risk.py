import unittest

from customer_success.config import Config
from customer_success.health import compute_health
from customer_success.models import HealthSnapshot, Signals
from customer_success.risk import assess_risk, compute_contributors


def _healthy_health(score=90.0):
    return HealthSnapshot(account_id="a", as_of="2026-11-20", score=score,
                          breakdown={"usage": score}, groups_present=["usage"],
                          status="ok")


def _signals(**overrides):
    data = dict(account_id="a", as_of="2026-11-20")
    data.update(overrides)
    return Signals(**data)


class TestRiskTiers(unittest.TestCase):
    def setUp(self):
        self.config = Config.from_env(data_dir="/tmp/x")

    def test_score_tier_boundaries(self):
        cases = [(90.0, "low"), (75.0, "low"), (74.9, "medium"),
                 (60.0, "medium"), (59.9, "high"), (45.0, "high"),
                 (44.9, "critical")]
        for score, expected in cases:
            risk = assess_risk(_signals(), _healthy_health(score), self.config)
            self.assertEqual(risk.tier, expected, f"score {score}")
            self.assertAlmostEqual(risk.risk_score, 100.0 - score, places=2)

    def test_insufficient_data_gives_unknown_tier(self):
        health = HealthSnapshot(account_id="a", as_of="2026-11-20", score=None,
                                breakdown={}, groups_present=[],
                                status="insufficient_data")
        risk = assess_risk(_signals(), health, self.config)
        self.assertEqual(risk.tier, "unknown")
        self.assertIsNone(risk.risk_score)
        self.assertIn("insufficient data", risk.reason)

    def test_failed_payments_escalate_to_high(self):
        risk = assess_risk(_signals(failed_payments=2),
                           _healthy_health(90.0), self.config)
        self.assertEqual(risk.tier, "high")
        self.assertIn("failed payments", risk.reason)

    def test_sev1_pileup_escalates_to_high(self):
        risk = assess_risk(_signals(sev1_open=2), _healthy_health(90.0), self.config)
        self.assertEqual(risk.tier, "high")

    def test_renewal_soon_with_weak_health_escalates_to_critical(self):
        risk = assess_risk(_signals(), _healthy_health(55.0), self.config,
                           days_to_renewal=20)
        self.assertEqual(risk.tier, "critical")
        self.assertIn("renewal in 20 days", risk.reason)

    def test_renewal_soon_with_strong_health_does_not_escalate(self):
        risk = assess_risk(_signals(), _healthy_health(80.0), self.config,
                           days_to_renewal=20)
        self.assertEqual(risk.tier, "low")

    def test_single_failed_payment_does_not_escalate(self):
        risk = assess_risk(_signals(failed_payments=1),
                           _healthy_health(90.0), self.config)
        self.assertEqual(risk.tier, "low")


class TestContributors(unittest.TestCase):
    def test_contributors_ranked_most_damaging_first(self):
        sig = _signals(failed_payments=1, open_tickets=1, csat=3.0,
                        champion_activity=2.0)
        health = _healthy_health(50.0)
        contributors = compute_contributors(sig, health)
        self.assertTrue(contributors)
        impacts = [c["impact"] for c in contributors]
        self.assertEqual(impacts, sorted(impacts))
        self.assertEqual(contributors[0]["signal"], "failed_payments")

    def test_healthy_signals_have_no_contributors(self):
        sig = _signals(logins_per_seat_per_week=6.0, features_adopted=10,
                       features_total=10, csat=4.8, champion_activity=9.0,
                       qbrs_attended=4, qbrs_total=4)
        self.assertEqual(compute_contributors(sig, _healthy_health(95.0)), [])

    def test_low_csat_is_a_contributor(self):
        sig = _signals(csat=2.0)
        contributors = compute_contributors(sig, _healthy_health(50.0))
        self.assertEqual([c["signal"] for c in contributors], ["csat"])

    def test_end_to_end_deteriorating_account_is_critical(self):
        # Cascade numbers from the demo portfolio.
        sig = Signals(account_id="acct-cascade", as_of="2026-11-20",
                      logins_per_seat_per_week=1.2, features_adopted=2,
                      features_total=10, seats_used=9,
                      open_tickets=7, sev1_open=2, sev2_open=3, csat=2.4,
                      overdue_invoices=2, failed_payments=2,
                      qbrs_attended=0, qbrs_total=4, champion_activity=1.5)
        config = Config.from_env(data_dir="/tmp/x")
        health = compute_health(sig, 25, config)
        risk = assess_risk(sig, health, config, days_to_renewal=23)
        self.assertEqual(risk.tier, "critical")
        self.assertAlmostEqual(health.score, 16.83, places=2)
        # 7 open tickets (2 sev-1, 3 sev-2) cost -138 points: the top driver.
        self.assertEqual(risk.contributors[0]["signal"], "open_tickets")
        self.assertIn("failed_payments",
                      {c["signal"] for c in risk.contributors})


if __name__ == "__main__":
    unittest.main()
