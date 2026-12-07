"""Weighted account-health scoring.

Four signal groups (usage, support, billing, engagement) each produce a
0-100 sub-score from the signals actually present. The account score is the
weight-renormalised mean of the groups present. Fewer than
``min_signal_groups`` present groups means the honest outcome is
``insufficient_data`` — never a confident-looking score built from almost
nothing.
"""

from __future__ import annotations

from .config import Config
from .models import HealthSnapshot, Signals, _clamp

GROUPS = ("usage", "support", "billing", "engagement")

# Target: healthy accounts see ~5 logins per seat per week.
LOGINS_TARGET = 5.0


def score_usage(signals: Signals, seats_purchased: int) -> float | None:
    """0-100 usage sub-score, or None when no usage signal is present."""
    parts: list[float] = []
    if signals.logins_per_seat_per_week is not None:
        parts.append(_clamp(signals.logins_per_seat_per_week / LOGINS_TARGET * 100.0))
    if signals.features_adopted is not None and signals.features_total:
        parts.append(_clamp(signals.features_adopted / signals.features_total * 100.0))
    if signals.seats_used is not None and seats_purchased > 0:
        parts.append(_clamp(signals.seats_used / seats_purchased * 100.0))
    if not parts:
        return None
    return round(sum(parts) / len(parts), 2)


def score_support(signals: Signals) -> float | None:
    """0-100 support sub-score, or None when no support signal is present."""
    if (signals.open_tickets is None and signals.sev1_open is None
            and signals.sev2_open is None and signals.csat is None):
        return None
    open_tickets = signals.open_tickets or 0
    sev1 = signals.sev1_open or 0
    sev2 = signals.sev2_open or 0
    ticket_score = _clamp(100.0 - 12.0 * open_tickets - 15.0 * sev1 - 8.0 * sev2)
    if signals.csat is not None:
        csat_score = _clamp(signals.csat / 5.0 * 100.0)
        return round(0.5 * ticket_score + 0.5 * csat_score, 2)
    return round(ticket_score, 2)


def score_billing(signals: Signals) -> float | None:
    """0-100 billing sub-score, or None when no billing signal is present."""
    if signals.overdue_invoices is None and signals.failed_payments is None:
        return None
    overdue = signals.overdue_invoices or 0
    failed = signals.failed_payments or 0
    return round(_clamp(100.0 - 25.0 * overdue - 40.0 * failed), 2)


def score_engagement(signals: Signals) -> float | None:
    """0-100 engagement sub-score, or None when no engagement signal."""
    parts: list[float] = []
    if signals.qbrs_attended is not None and signals.qbrs_total:
        parts.append(_clamp(signals.qbrs_attended / signals.qbrs_total * 100.0))
    if signals.champion_activity is not None:
        parts.append(_clamp(signals.champion_activity / 10.0 * 100.0))
    if not parts:
        return None
    return round(sum(parts) / len(parts), 2)


_GROUP_SCORERS = {
    "usage": score_usage,
    "support": score_support,
    "billing": score_billing,
    "engagement": score_engagement,
}

_GROUP_WEIGHTS = {
    "usage": "weight_usage",
    "support": "weight_support",
    "billing": "weight_billing",
    "engagement": "weight_engagement",
}


def compute_health(signals: Signals, seats_purchased: int,
                   config: Config, previous: HealthSnapshot | None = None) -> HealthSnapshot:
    """Score one observation, with a breakdown and trend vs the last snapshot."""
    breakdown: dict[str, float] = {}
    for group in GROUPS:
        scorer = _GROUP_SCORERS[group]
        if group == "usage":
            sub = scorer(signals, seats_purchased)
        else:
            sub = scorer(signals)
        if sub is not None:
            breakdown[group] = sub

    if len(breakdown) < config.min_signal_groups:
        return HealthSnapshot(
            account_id=signals.account_id,
            as_of=signals.as_of,
            score=None,
            breakdown=breakdown,
            groups_present=sorted(breakdown),
            status="insufficient_data",
            trend=None,
        )

    total_weight = sum(getattr(config, _GROUP_WEIGHTS[g]) for g in breakdown)
    score = round(
        sum(breakdown[g] * getattr(config, _GROUP_WEIGHTS[g]) for g in breakdown) / total_weight,
        2,
    )
    trend = None
    if previous is not None and previous.score is not None:
        trend = round(score - previous.score, 2)
    return HealthSnapshot(
        account_id=signals.account_id,
        as_of=signals.as_of,
        score=score,
        breakdown=breakdown,
        groups_present=sorted(breakdown),
        status="ok",
        trend=trend,
    )
