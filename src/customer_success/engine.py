"""Engine: orchestrates ingest -> health -> risk -> renewals -> plays -> alerts.

One ``refresh`` pass recomputes every account from its latest signals and
persists snapshots, assessments, play recommendations, and alerts. The
engine is deliberately boring: each step is a pure function over stored
state, so every stage is independently testable.
"""

from __future__ import annotations

from datetime import date

from . import alerts as alerting
from . import plays as playbook
from .config import Config
from .health import compute_health
from .models import Account, Signals
from .providers import FakeSummariser, Summariser
from .renewals import days_to_renewal, forecast_renewal, portfolio_rollup
from .risk import assess_risk
from .store import Store


class Engine:
    def __init__(self, store: Store, config: Config,
                 summariser: Summariser | None = None):
        self.store = store
        self.config = config
        self.summariser = summariser or FakeSummariser()

    # -- ingest --------------------------------------------------------
    def register_account(self, account: Account, actor: str = "system") -> Account:
        self.store.add_account(account)
        self.store.append_audit(actor, "account_registered", "account",
                                account.id, f"{account.name} ({account.plan_tier})")
        return account

    def ingest_signals(self, signals: Signals, actor: str = "system") -> Signals:
        self.store.add_signals(signals)
        self.store.append_audit(actor, "signals_ingested", "account",
                                signals.account_id, f"as of {signals.as_of}")
        return signals

    # -- scoring -------------------------------------------------------
    def score_account(self, account_id: str, actor: str = "system") -> dict:
        """Score one account end-to-end and persist every artefact."""
        account = self.store.get_account(account_id)
        signals = self.store.latest_signals(account_id)
        if signals is None:
            raise ValueError(f"no signals recorded for account {account_id!r}")
        previous = self.store.latest_health(account_id)
        health = compute_health(signals, account.seats_purchased, self.config, previous)
        self.store.add_health_snapshot(health)
        days = days_to_renewal(account, date.today())
        risk = assess_risk(signals, health, self.config, days_to_renewal=days)
        self.store.add_risk_assessment(risk)
        forecast = forecast_renewal(account, risk, signals, self.config, date.today())
        plays = playbook.recommend_plays(risk, signals, self.store, self.config, actor)
        self.store.append_audit(actor, "account_scored", "account", account_id,
                                f"health={health.score} tier={risk.tier}")
        return {"account": account, "health": health, "risk": risk,
                "forecast": forecast, "plays": plays}

    def refresh_all(self, actor: str = "system") -> dict:
        """Score every account with signals, then evaluate alert rules."""
        results = {}
        for account in self.store.list_accounts():
            if self.store.latest_signals(account.id) is None:
                continue
            results[account.id] = self.score_account(account.id, actor=actor)
        fired = alerting.evaluate_alerts(self.store, self.config, actor=actor)
        return {"accounts": results, "alerts_fired": fired}

    # -- reads ---------------------------------------------------------
    def portfolio(self) -> dict:
        forecasts = []
        for account in self.store.list_accounts():
            risk = self.store.latest_risk(account.id)
            signals = self.store.latest_signals(account.id)
            forecasts.append(forecast_renewal(account, risk, signals,
                                              self.config, date.today()))
        return portfolio_rollup(forecasts)

    def at_risk_accounts(self) -> list[dict]:
        """Accounts at high/critical risk, worst first."""
        out = []
        for account in self.store.list_accounts():
            risk = self.store.latest_risk(account.id)
            health = self.store.latest_health(account.id)
            if risk is not None and risk.tier in ("high", "critical"):
                out.append({"account": account, "risk": risk, "health": health})
        order = {"critical": 0, "high": 1}
        out.sort(key=lambda r: (order[r["risk"].tier],
                                r["health"].score if r["health"] and r["health"].score is not None else 999))
        return out
