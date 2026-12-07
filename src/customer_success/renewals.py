"""Renewal forecasting: per-account likelihood + ARR at risk, portfolio rollup."""

from __future__ import annotations

from datetime import date

from .config import Config
from .models import Account, RenewalForecast, RiskAssessment, Signals

_BASE_LIKELIHOOD = {
    "low": "likelihood_low",
    "medium": "likelihood_medium",
    "high": "likelihood_high",
    "critical": "likelihood_critical",
    "unknown": "likelihood_unknown",
}


def parse_date(value: str) -> date:
    return date.fromisoformat(value)


def days_to_renewal(account: Account, today: date) -> int:
    return (parse_date(account.renewal_date) - today).days


def forecast_renewal(account: Account, risk: RiskAssessment | None,
                     signals: Signals | None, config: Config,
                     today: date) -> RenewalForecast:
    """Forecast one account's renewal.

    Base likelihood comes from the risk tier; adjustments are small,
    signed, and explainable: overdue invoices and a missing champion
    drag it down, a recently attended QBR lifts it slightly.
    """
    tier = risk.tier if risk is not None else "unknown"
    likelihood = getattr(config, _BASE_LIKELIHOOD[tier])
    if signals is not None:
        if (signals.overdue_invoices or 0) > 0:
            likelihood -= 0.15
        if (signals.failed_payments or 0) > 0:
            likelihood -= 0.10
        if not account.has_champion():
            likelihood -= 0.10
        if signals.qbrs_attended and signals.qbrs_total \
                and signals.qbrs_attended >= signals.qbrs_total:
            likelihood += 0.05
    likelihood = max(0.05, min(0.98, round(likelihood, 4)))
    days = days_to_renewal(account, today)
    return RenewalForecast(
        account_id=account.id,
        renewal_date=account.renewal_date,
        days_to_renewal=days,
        likelihood=likelihood,
        arr=account.arr,
        arr_at_risk=round(account.arr * (1.0 - likelihood), 2),
        tier=tier,
    )


def portfolio_rollup(forecasts: list[RenewalForecast]) -> dict:
    """Roll a list of forecasts up to portfolio totals."""
    total_arr = round(sum(f.arr for f in forecasts), 2)
    total_at_risk = round(sum(f.arr_at_risk for f in forecasts), 2)
    weighted_likelihood = (
        round(sum(f.arr * f.likelihood for f in forecasts) / total_arr, 4)
        if total_arr > 0 else 0.0
    )
    by_tier: dict[str, dict] = {}
    for f in forecasts:
        bucket = by_tier.setdefault(f.tier, {"accounts": 0, "arr": 0.0, "arr_at_risk": 0.0})
        bucket["accounts"] += 1
        bucket["arr"] = round(bucket["arr"] + f.arr, 2)
        bucket["arr_at_risk"] = round(bucket["arr_at_risk"] + f.arr_at_risk, 2)
    return {
        "accounts": len(forecasts),
        "total_arr": total_arr,
        "total_arr_at_risk": total_at_risk,
        "weighted_renewal_likelihood": weighted_likelihood,
        "by_tier": by_tier,
    }
