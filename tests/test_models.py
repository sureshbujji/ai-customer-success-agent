import unittest

from customer_success.errors import ValidationError
from customer_success.models import (
    Account,
    Alert,
    AuditEntry,
    Contact,
    HealthSnapshot,
    Play,
    RiskAssessment,
    Signals,
)


def _account(**overrides):
    data = dict(id="acct-1", name="Acme", plan_tier="growth", arr=50000.0,
                start_date="2025-01-01", renewal_date="2027-01-01",
                seats_purchased=10, csm_owner="Priya")
    data.update(overrides)
    return Account(**data)


class TestAccount(unittest.TestCase):
    def test_round_trip(self):
        acct = _account(contacts=[Contact(name="Dana", email="d@x.example",
                                          role="VP", is_champion=True)])
        restored = Account.from_dict(acct.to_dict())
        self.assertEqual(restored, acct)
        self.assertTrue(restored.has_champion())

    def test_no_champion(self):
        self.assertFalse(_account().has_champion())

    def test_bad_plan_tier_rejected(self):
        with self.assertRaises(ValidationError):
            _account(plan_tier="platinum").validate()

    def test_negative_arr_rejected(self):
        with self.assertRaises(ValidationError):
            _account(arr=-1).validate()

    def test_empty_id_rejected(self):
        with self.assertRaises(ValidationError):
            _account(id="  ").validate()


class TestSignals(unittest.TestCase):
    def test_round_trip(self):
        sig = Signals(account_id="acct-1", as_of="2026-11-20",
                      logins_per_seat_per_week=3.0, csat=4.2)
        self.assertEqual(Signals.from_dict(sig.to_dict()), sig)

    def test_csat_out_of_range_rejected(self):
        with self.assertRaises(ValidationError):
            Signals(account_id="a", as_of="2026-11-20", csat=5.5).validate()

    def test_champion_activity_out_of_range_rejected(self):
        with self.assertRaises(ValidationError):
            Signals(account_id="a", as_of="2026-11-20",
                    champion_activity=11.0).validate()

    def test_negative_ticket_count_rejected(self):
        with self.assertRaises(ValidationError):
            Signals(account_id="a", as_of="2026-11-20", open_tickets=-2).validate()


class TestOtherModels(unittest.TestCase):
    def test_health_snapshot_round_trip(self):
        snap = HealthSnapshot(account_id="a", as_of="2026-11-20", score=71.5,
                              breakdown={"usage": 80.0}, groups_present=["usage"],
                              status="ok", trend=-3.0)
        self.assertEqual(HealthSnapshot.from_dict(snap.to_dict()), snap)

    def test_risk_assessment_round_trip(self):
        risk = RiskAssessment(account_id="a", as_of="2026-11-20", tier="high",
                              risk_score=55.0,
                              contributors=[{"signal": "csat", "impact": -10.0,
                                             "detail": "CSAT low"}],
                              reason="health score 45.0")
        self.assertEqual(RiskAssessment.from_dict(risk.to_dict()), risk)

    def test_play_round_trip(self):
        play = Play(id="play-0001", account_id="a", play_type="training_offer",
                    title="Training", description="d", tier_trigger="high")
        self.assertEqual(Play.from_dict(play.to_dict()), play)

    def test_alert_round_trip(self):
        alert = Alert(id="alert-0001", account_id="a", rule="critical_risk",
                      severity="critical", message="m", delivery="immediate",
                      created_at="2026-11-20T00:00:00+00:00")
        self.assertEqual(Alert.from_dict(alert.to_dict()), alert)

    def test_audit_entry_round_trip(self):
        entry = AuditEntry(seq=1, timestamp="2026-11-20T00:00:00+00:00",
                           actor="cli", action="play_approved", entity_type="play",
                           entity_id="play-0001", detail="ok")
        self.assertEqual(AuditEntry.from_dict(entry.to_dict()), entry)


if __name__ == "__main__":
    unittest.main()
