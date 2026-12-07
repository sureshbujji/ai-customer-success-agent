"""Explainable churn-risk prediction.

Risk tiers come from the health score with rule-based escalations for
hard signals (repeated failed payments, sev-1 ticket pile-ups, a renewal
coming due while health is weak). Every at-risk assessment lists its top
contributing signals, ranked by negative impact, so a CSM can see *why*.
Thin data produces tier ``unknown`` — never a confident prediction from
almost no signals.
"""

from __future__ import annotations

from .config import Config
from .models import HealthSnapshot, RiskAssessment, Signals, _clamp

# Escalation rules: (condition, minimum tier) — applied after the
# score-based tier is chosen.
ESCALATION_ORDER = ("low", "medium", "high", "critical")


def _tier_for_score(score: float, config: Config) -> str:
    if score >= config.tier_low_min:
        return "low"
    if score >= config.tier_medium_min:
        return "medium"
    if score >= config.tier_high_min:
        return "high"
    return "critical"


def _escalate(tier: str, minimum: str) -> str:
    if ESCALATION_ORDER.index(minimum) > ESCALATION_ORDER.index(tier):
        return minimum
    return tier


def compute_contributors(signals: Signals, health: HealthSnapshot) -> list[dict]:
    """Top negative signal contributions, most damaging first.

    Each contribution is expressed in health points lost relative to a
    perfect score for that group, so the numbers are comparable across
    signal types.
    """
    contributors: list[dict] = []
    if signals.failed_payments:
        contributors.append({
            "signal": "failed_payments",
            "impact": round(-40.0 * signals.failed_payments, 2),
            "detail": f"{signals.failed_payments} failed payment(s)",
        })
    if signals.overdue_invoices:
        contributors.append({
            "signal": "overdue_invoices",
            "impact": round(-25.0 * signals.overdue_invoices, 2),
            "detail": f"{signals.overdue_invoices} overdue invoice(s)",
        })
    if signals.open_tickets:
        impact = -12.0 * signals.open_tickets
        if signals.sev1_open:
            impact -= 15.0 * signals.sev1_open
        if signals.sev2_open:
            impact -= 8.0 * signals.sev2_open
        contributors.append({
            "signal": "open_tickets",
            "impact": round(impact, 2),
            "detail": f"{signals.open_tickets} open ticket(s)"
                       + (f", {signals.sev1_open} sev-1" if signals.sev1_open else ""),
        })
    if signals.csat is not None and signals.csat < 4.0:
        contributors.append({
            "signal": "csat",
            "impact": round(-(4.0 - signals.csat) * 20.0, 2),
            "detail": f"CSAT {signals.csat:.1f}/5 below the 4.0 bar",
        })
    if signals.logins_per_seat_per_week is not None and signals.logins_per_seat_per_week < 5.0:
        contributors.append({
            "signal": "logins",
            "impact": round(-(5.0 - signals.logins_per_seat_per_week) / 5.0 * 100.0 * 0.35, 2),
            "detail": f"only {signals.logins_per_seat_per_week} logins/seat/week",
        })
    if (signals.features_adopted is not None and signals.features_total
            and signals.features_adopted / signals.features_total < 0.5):
        adoption = signals.features_adopted / signals.features_total
        contributors.append({
            "signal": "feature_adoption",
            "impact": round(-(0.5 - adoption) / 0.5 * 100.0 * 0.35, 2),
            "detail": f"only {adoption:.0%} of key features adopted",
        })
    if signals.champion_activity is not None and signals.champion_activity < 4.0:
        contributors.append({
            "signal": "champion_activity",
            "impact": round(-(4.0 - signals.champion_activity) / 4.0 * 100.0 * 0.20, 2),
            "detail": f"champion activity {signals.champion_activity}/10 is low",
        })
    if (signals.qbrs_attended is not None and signals.qbrs_total
            and signals.qbrs_attended / signals.qbrs_total < 0.5):
        contributors.append({
            "signal": "qbr_attendance",
            "impact": round(-25.0, 2),
            "detail": f"attended {signals.qbrs_attended}/{signals.qbrs_total} recent QBRs",
        })
    contributors.sort(key=lambda c: c["impact"])
    return contributors


def assess_risk(signals: Signals, health: HealthSnapshot, config: Config,
                days_to_renewal: int | None = None) -> RiskAssessment:
    """Assess churn risk for one account observation."""
    if health.status != "ok" or health.score is None:
        return RiskAssessment(
            account_id=signals.account_id,
            as_of=signals.as_of,
            tier="unknown",
            risk_score=None,
            contributors=compute_contributors(signals, health),
            reason="insufficient data: fewer than "
                   f"{config.min_signal_groups} signal groups present",
        )

    tier = _tier_for_score(health.score, config)
    reasons = [f"health score {health.score:.1f}"]
    if (signals.failed_payments or 0) >= 2:
        tier = _escalate(tier, "high")
        reasons.append("2+ failed payments")
    if (signals.sev1_open or 0) >= 2:
        tier = _escalate(tier, "high")
        reasons.append("2+ sev-1 tickets open")
    if days_to_renewal is not None and days_to_renewal <= config.renewal_soon_days \
            and health.score < config.tier_medium_min:
        tier = _escalate(tier, "critical")
        reasons.append(f"renewal in {days_to_renewal} days with weak health")

    risk_score = round(_clamp(100.0 - health.score), 2)
    return RiskAssessment(
        account_id=signals.account_id,
        as_of=signals.as_of,
        tier=tier,
        risk_score=risk_score,
        contributors=compute_contributors(signals, health),
        reason="; ".join(reasons),
    )
