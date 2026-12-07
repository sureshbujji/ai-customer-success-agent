import tempfile
import unittest

from customer_success.briefs import generate_brief, render_brief
from customer_success.config import Config
from customer_success.demo import load_demo
from customer_success.models import Account, Contact, HealthSnapshot, RiskAssessment, RenewalForecast
from customer_success.providers import FakeSummariser
from customer_success.store import Store


def _account(**overrides):
    data = dict(id="acct-1", name="Acme Corp", plan_tier="growth", arr=80000.0,
                start_date="2025-01-01", renewal_date="2027-01-01",
                seats_purchased=20, csm_owner="Priya",
                contacts=[Contact(name="Dana", email="d@x.example",
                                  role="VP", is_champion=True)])
    data.update(overrides)
    return Account(**data)


class TestRenderBrief(unittest.TestCase):
    def test_healthy_account_brief(self):
        health = HealthSnapshot(account_id="acct-1", as_of="2026-11-20", score=88.0,
                                breakdown={"usage": 90.0, "support": 85.0},
                                groups_present=["usage", "support"], status="ok",
                                trend=2.5)
        risk = RiskAssessment(account_id="acct-1", as_of="2026-11-20", tier="low",
                              risk_score=12.0, contributors=[], reason="health score 88.0")
        forecast = RenewalForecast(account_id="acct-1", renewal_date="2027-01-01",
                                   days_to_renewal=40, likelihood=0.95, arr=80000.0,
                                   arr_at_risk=4000.0, tier="low")
        brief = render_brief(_account(), health, risk, forecast, [])
        self.assertIn("# QBR Brief — Acme Corp", brief)
        self.assertIn("88.0 / 100", brief)
        self.assertIn("Risk tier: **low**", brief)
        self.assertIn("Renewal likelihood: 95%", brief)
        self.assertIn("$4,000.00", brief)
        self.assertIn("expansion goals", brief)  # healthy talking point

    def test_insufficient_data_brief_is_honest(self):
        health = HealthSnapshot(account_id="acct-1", as_of="2026-11-20", score=None,
                                breakdown={"usage": 60.0}, groups_present=["usage"],
                                status="insufficient_data")
        risk = RiskAssessment(account_id="acct-1", as_of="2026-11-20", tier="unknown",
                              risk_score=None, contributors=[],
                              reason="insufficient data")
        brief = render_brief(_account(), health, risk, None, [])
        self.assertIn("insufficient data", brief)
        self.assertIn("Risk tier: **unknown**", brief)
        self.assertNotIn("None / 100", brief)

    def test_missing_champion_talking_point(self):
        brief = render_brief(_account(contacts=[]), None, None, None, [])
        self.assertIn("No champion identified", brief)

    def test_plays_listed_in_brief(self):
        from customer_success.models import Play
        play = Play(id="play-0001", account_id="acct-1", play_type="training_offer",
                    title="Targeted training offer", description="Offer training.",
                    tier_trigger="high", status="recommended")
        brief = render_brief(_account(), None, None, None, [play])
        self.assertIn("Targeted training offer", brief)

    def test_fake_summariser_dedupes_talking_points(self):
        summariser = FakeSummariser()
        points = ["Ask about blockers.", "Ask about blockers.", "  Review goals.  "]
        self.assertEqual(summariser.summarise(points),
                         ["Ask about blockers.", "Review goals."])

    def test_brief_uses_summariser(self):
        health = HealthSnapshot(account_id="acct-1", as_of="2026-11-20", score=50.0,
                                breakdown={}, groups_present=[], status="ok")
        brief = render_brief(_account(), health, None, None, [],
                             summariser=FakeSummariser())
        self.assertIn("Talking points", brief)


class TestGenerateBrief(unittest.TestCase):
    def test_generate_from_demo_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Config.from_env(data_dir=tmp)
            store = Store(tmp)
            load_demo(store, config)
            brief = generate_brief(store, "acct-cascade", config)
            self.assertIn("Cascade Analytics", brief)
            self.assertIn("critical", brief.lower())
            self.assertIn("ARR at risk", brief)

    def test_generate_for_unknown_account_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Config.from_env(data_dir=tmp)
            store = Store(tmp)
            from customer_success.errors import NotFoundError
            with self.assertRaises(NotFoundError):
                generate_brief(store, "ghost", config)


if __name__ == "__main__":
    unittest.main()
