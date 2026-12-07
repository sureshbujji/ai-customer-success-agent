import unittest
from datetime import date

from customer_success.config import Config
from customer_success.models import Account, Contact, RiskAssessment, Signals
from customer_success.renewals import (
    days_to_renewal,
    forecast_renewal,
    portfolio_rollup,
)
from customer_success.models import RenewalForecast


def _account(**overrides):
    data = dict(id="acct-1", name="Acme", plan_tier="growth", arr=100000.0,
                start_date="2025-01-01", renewal_date="2027-01-01",
                seats_purchased=10, csm_owner="Priya",
                contacts=[Contact(name="Dana", email="d@x.example",
                                  role="VP", is_champion=True)])
    data.update(overrides)
    return Account(**data)


def _risk(tier="low"):
    return RiskAssessment(account_id="acct-1", as_of="2026-11-20", tier=tier,
                          risk_score=10.0, contributors=[], reason="ok")


class TestDaysToRenewal(unittest.TestCase):
    def test_future_renewal(self):
        acct = _account(renewal_date="2027-01-01")
        self.assertEqual(days_to_renewal(acct, date(2026, 11, 22)), 40)

    def test_past_renewal_is_negative(self):
        acct = _account(renewal_date="2026-01-01")
        self.assertLess(days_to_renewal(acct, date(2026, 11, 22)), 0)


class TestForecast(unittest.TestCase):
    def setUp(self):
        self.config = Config.from_env(data_dir="/tmp/x")
        self.today = date(2026, 11, 22)

    def test_low_tier_with_full_qbr_attendance(self):
        # 0.95 base + 0.05 full-QBR bonus, clamped at 0.98.
        sig = Signals(account_id="acct-1", as_of="2026-11-20",
                      qbrs_attended=4, qbrs_total=4)
        f = forecast_renewal(_account(), _risk("low"), sig, self.config, self.today)
        self.assertAlmostEqual(f.likelihood, 0.98)
        self.assertAlmostEqual(f.arr_at_risk, 2000.0)

    def test_overdue_and_missing_champion_drag_likelihood(self):
        # critical 0.35 - 0.15 overdue - 0.10 failed - 0.10 no champion -> 0.0 -> clamp 0.05
        acct = _account(contacts=[])
        sig = Signals(account_id="acct-1", as_of="2026-11-20",
                      overdue_invoices=2, failed_payments=2)
        f = forecast_renewal(acct, _risk("critical"), sig, self.config, self.today)
        self.assertAlmostEqual(f.likelihood, 0.05)
        self.assertAlmostEqual(f.arr_at_risk, 95000.0)

    def test_unknown_tier_uses_fallback_likelihood(self):
        f = forecast_renewal(_account(), _risk("unknown"), None, self.config, self.today)
        self.assertAlmostEqual(f.likelihood, 0.50)

    def test_no_risk_assessment_uses_unknown(self):
        f = forecast_renewal(_account(), None, None, self.config, self.today)
        self.assertEqual(f.tier, "unknown")
        self.assertAlmostEqual(f.likelihood, 0.50)

    def test_likelihood_never_exceeds_cap(self):
        sig = Signals(account_id="acct-1", as_of="2026-11-20",
                      qbrs_attended=4, qbrs_total=4)
        f = forecast_renewal(_account(), _risk("low"), sig, self.config, self.today)
        self.assertLessEqual(f.likelihood, 0.98)


class TestPortfolioRollup(unittest.TestCase):
    def test_rollup_totals_and_weighting(self):
        forecasts = [
            RenewalForecast(account_id="a", renewal_date="2027-01-01",
                            days_to_renewal=40, likelihood=0.9, arr=100000.0,
                            arr_at_risk=10000.0, tier="low"),
            RenewalForecast(account_id="b", renewal_date="2027-01-01",
                            days_to_renewal=40, likelihood=0.5, arr=100000.0,
                            arr_at_risk=50000.0, tier="high"),
        ]
        rollup = portfolio_rollup(forecasts)
        self.assertEqual(rollup["accounts"], 2)
        self.assertEqual(rollup["total_arr"], 200000.0)
        self.assertEqual(rollup["total_arr_at_risk"], 60000.0)
        self.assertAlmostEqual(rollup["weighted_renewal_likelihood"], 0.7)
        self.assertEqual(rollup["by_tier"]["low"]["accounts"], 1)
        self.assertEqual(rollup["by_tier"]["high"]["arr_at_risk"], 50000.0)

    def test_empty_portfolio(self):
        rollup = portfolio_rollup([])
        self.assertEqual(rollup["accounts"], 0)
        self.assertEqual(rollup["total_arr"], 0)
        self.assertEqual(rollup["weighted_renewal_likelihood"], 0.0)


if __name__ == "__main__":
    unittest.main()
