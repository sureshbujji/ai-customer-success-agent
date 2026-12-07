"""Alerting: threshold rules, immediate vs digest delivery, cooldowns.

Rules:
- ``health_drop`` — health fell by >= threshold points since last snapshot.
- ``critical_risk`` — account assessed at the critical tier.
- ``renewal_soon`` — renewal within the configured window.

Each (rule, account) pair has a persisted cooldown: while it is active the
same alert does not re-fire. Immediate alerts are delivered at once;
digest alerts accumulate and are flushed as a daily digest.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .config import Config
from .models import Account, Alert, HealthSnapshot, RiskAssessment
from .store import Store, utc_now_iso

RULES = ("health_drop", "critical_risk", "renewal_soon")


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _cooldown_active(store: Store, rule: str, account_id: str,
                     cooldown_hours: int, now: datetime) -> bool:
    last = store.last_alert_fired(rule, account_id)
    if last is None or cooldown_hours <= 0:
        return False
    return now - _parse_iso(last) < timedelta(hours=cooldown_hours)


def evaluate_alerts(store: Store, config: Config, now: datetime | None = None,
                    actor: str = "system") -> list[Alert]:
    """Evaluate all alert rules across all accounts.

    Returns the alerts fired in this run. Cooldowns suppress re-fires.
    """
    now = now or datetime.now(timezone.utc)
    fired: list[Alert] = []
    for account in store.list_accounts():
        health = store.latest_health(account.id)
        risk = store.latest_risk(account.id)
        if health is not None and health.score is not None and health.trend is not None:
            if health.trend <= -config.health_drop_threshold and not _cooldown_active(
                    store, "health_drop", account.id, config.alert_cooldown_hours, now):
                fired.append(_fire(store, account, "health_drop", "warning",
                                   f"Health dropped {health.trend:+.1f} points to "
                                   f"{health.score:.1f} for {account.name}.",
                                   "immediate", now, actor))
        if risk is not None and risk.tier == "critical" and not _cooldown_active(
                store, "critical_risk", account.id, config.alert_cooldown_hours, now):
            fired.append(_fire(store, account, "critical_risk", "critical",
                               f"{account.name} is at CRITICAL churn risk "
                               f"(score {risk.risk_score:.1f}).",
                               "immediate", now, actor))
        if risk is not None:
            from .renewals import days_to_renewal
            from datetime import date
            days = days_to_renewal(account, date.today())
            if 0 <= days <= config.renewal_soon_days and not _cooldown_active(
                    store, "renewal_soon", account.id, config.alert_cooldown_hours, now):
                fired.append(_fire(store, account, "renewal_soon", "warning",
                                   f"{account.name} renews in {days} days "
                                   f"(likelihood {risk.tier} tier).",
                                   "digest", now, actor))
    return fired


def _fire(store: Store, account: Account, rule: str, severity: str,
          message: str, delivery: str, now: datetime, actor: str) -> Alert:
    alert = Alert(
        id=store.next_alert_id(),
        account_id=account.id,
        rule=rule,
        severity=severity,
        message=message,
        delivery=delivery,
        created_at=now.isoformat(timespec="seconds"),
        status="fired",
    )
    store.add_alert(alert)
    store.record_alert_fired(rule, account.id, alert.created_at)
    store.append_audit(actor, "alert_fired", "alert", alert.id,
                       f"{rule} for {account.id}: {message}")
    return alert


def acknowledge_alert(store: Store, alert_id: str, actor: str) -> Alert:
    from .errors import NotFoundError, ValidationError

    alerts = {a.id: a for a in store.list_alerts()}
    alert = alerts.get(alert_id)
    if alert is None:
        raise NotFoundError(f"no alert with id {alert_id!r}")
    if alert.status != "fired":
        raise ValidationError(f"alert {alert_id} is {alert.status}; only fired alerts "
                              "can be acknowledged")
    alert.status = "acknowledged"
    store.update_alert(alert)
    store.append_audit(actor, "alert_acknowledged", "alert", alert.id, alert.message)
    return alert


def flush_digest(store: Store, actor: str = "system") -> list[Alert]:
    """Mark all fired digest alerts as digested; returns them."""
    digested = []
    for alert in store.list_alerts(status="fired"):
        if alert.delivery == "digest":
            alert.status = "digested"
            store.update_alert(alert)
            store.append_audit(actor, "alert_digested", "alert", alert.id, alert.message)
            digested.append(alert)
    return digested
