"""Persistence: atomic JSON state store + append-only JSONL audit log.

The state file is written via a temp file + ``os.replace`` so a crash
mid-write never leaves a half-written store behind. The audit log is
append-only by design — entries are never edited or deleted.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .errors import NotFoundError
from .models import Account, Alert, AuditEntry, HealthSnapshot, Play, RiskAssessment, Signals

STATE_FILENAME = "state.json"
AUDIT_FILENAME = "audit.jsonl"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    """JSON-backed store for accounts, signals, snapshots, plays, alerts."""

    def __init__(self, data_dir: str | Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.data_dir / STATE_FILENAME
        self.audit_path = self.data_dir / AUDIT_FILENAME
        self._state = self._load()

    # -- state ---------------------------------------------------------
    def _empty_state(self) -> dict:
        return {
            "accounts": {},
            "signals": {},  # account_id -> [signal dicts, as_of order]
            "health_history": {},  # account_id -> [snapshot dicts]
            "risk_history": {},  # account_id -> [assessment dicts]
            "plays": {},
            "alerts": {},
            "cooldowns": {},  # "rule:account_id" -> ISO timestamp of last fire
            "counters": {"play": 0, "alert": 0, "audit": 0},
        }

    def _load(self) -> dict:
        if not self.state_path.exists():
            return self._empty_state()
        with open(self.state_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        # Tolerate older/missing keys by merging over the empty shape.
        state = self._empty_state()
        state.update({k: v for k, v in data.items() if k in state})
        return state

    def save(self) -> None:
        """Atomically persist the whole state file."""
        fd, tmp_name = tempfile.mkstemp(
            dir=str(self.data_dir), prefix=".state-", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self._state, fh, indent=2, sort_keys=True)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, self.state_path)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    # -- accounts ------------------------------------------------------
    def add_account(self, account: Account) -> None:
        account.validate()
        self._state["accounts"][account.id] = account.to_dict()
        self.save()

    def get_account(self, account_id: str) -> Account:
        raw = self._state["accounts"].get(account_id)
        if raw is None:
            raise NotFoundError(f"no account with id {account_id!r}")
        return Account.from_dict(raw)

    def list_accounts(self) -> list[Account]:
        return [Account.from_dict(a) for a in self._state["accounts"].values()]

    # -- signals -------------------------------------------------------
    def add_signals(self, signals: Signals) -> None:
        signals.validate()
        self.get_account(signals.account_id)  # raises NotFoundError otherwise
        bucket = self._state["signals"].setdefault(signals.account_id, [])
        bucket.append(signals.to_dict())
        bucket.sort(key=lambda s: s["as_of"])
        self.save()

    def latest_signals(self, account_id: str) -> Signals | None:
        bucket = self._state["signals"].get(account_id, [])
        return Signals.from_dict(bucket[-1]) if bucket else None

    def signals_history(self, account_id: str) -> list[Signals]:
        return [Signals.from_dict(s) for s in self._state["signals"].get(account_id, [])]

    # -- health / risk history -----------------------------------------
    def add_health_snapshot(self, snapshot: HealthSnapshot) -> None:
        bucket = self._state["health_history"].setdefault(snapshot.account_id, [])
        bucket.append(snapshot.to_dict())
        self.save()

    def health_history(self, account_id: str) -> list[HealthSnapshot]:
        return [HealthSnapshot.from_dict(s) for s in self._state["health_history"].get(account_id, [])]

    def latest_health(self, account_id: str) -> HealthSnapshot | None:
        history = self.health_history(account_id)
        return history[-1] if history else None

    def add_risk_assessment(self, assessment: RiskAssessment) -> None:
        bucket = self._state["risk_history"].setdefault(assessment.account_id, [])
        bucket.append(assessment.to_dict())
        self.save()

    def latest_risk(self, account_id: str) -> RiskAssessment | None:
        history = [RiskAssessment.from_dict(r) for r in self._state["risk_history"].get(account_id, [])]
        return history[-1] if history else None

    # -- plays ---------------------------------------------------------
    def next_play_id(self) -> str:
        self._state["counters"]["play"] += 1
        return f"play-{self._state['counters']['play']:04d}"

    def add_play(self, play: Play) -> None:
        self._state["plays"][play.id] = play.to_dict()
        self.save()

    def get_play(self, play_id: str) -> Play:
        raw = self._state["plays"].get(play_id)
        if raw is None:
            raise NotFoundError(f"no play with id {play_id!r}")
        return Play.from_dict(raw)

    def list_plays(self, account_id: str | None = None, status: str | None = None) -> list[Play]:
        plays = [Play.from_dict(p) for p in self._state["plays"].values()]
        if account_id is not None:
            plays = [p for p in plays if p.account_id == account_id]
        if status is not None:
            plays = [p for p in plays if p.status == status]
        return plays

    def update_play(self, play: Play) -> None:
        if play.id not in self._state["plays"]:
            raise NotFoundError(f"no play with id {play.id!r}")
        self._state["plays"][play.id] = play.to_dict()
        self.save()

    # -- alerts / cooldowns --------------------------------------------
    def next_alert_id(self) -> str:
        self._state["counters"]["alert"] += 1
        return f"alert-{self._state['counters']['alert']:04d}"

    def add_alert(self, alert: Alert) -> None:
        self._state["alerts"][alert.id] = alert.to_dict()
        self.save()

    def list_alerts(self, account_id: str | None = None, status: str | None = None) -> list[Alert]:
        alerts = [Alert.from_dict(a) for a in self._state["alerts"].values()]
        if account_id is not None:
            alerts = [a for a in alerts if a.account_id == account_id]
        if status is not None:
            alerts = [a for a in alerts if a.status == status]
        return alerts

    def update_alert(self, alert: Alert) -> None:
        if alert.id not in self._state["alerts"]:
            raise NotFoundError(f"no alert with id {alert.id!r}")
        self._state["alerts"][alert.id] = alert.to_dict()
        self.save()

    def last_alert_fired(self, rule: str, account_id: str) -> str | None:
        return self._state["cooldowns"].get(f"{rule}:{account_id}")

    def record_alert_fired(self, rule: str, account_id: str, when: str) -> None:
        self._state["cooldowns"][f"{rule}:{account_id}"] = when
        self.save()

    def clear_cooldowns(self, rule: str | None = None, account_id: str | None = None) -> None:
        """Clear persisted alert cooldowns (used by tests/eval and ops resets).

        With no arguments all cooldowns are cleared; otherwise only the
        cooldowns matching the given rule and/or account are cleared.
        """
        if rule is None and account_id is None:
            self._state["cooldowns"] = {}
        else:
            self._state["cooldowns"] = {
                k: v for k, v in self._state["cooldowns"].items()
                if not ((rule is None or k.startswith(f"{rule}:"))
                        and (account_id is None or k.endswith(f":{account_id}")))
            }
        self.save()

    # -- audit log (append-only) ---------------------------------------
    def append_audit(self, actor: str, action: str, entity_type: str,
                     entity_id: str, detail: str = "") -> AuditEntry:
        self._state["counters"]["audit"] += 1
        entry = AuditEntry(
            seq=self._state["counters"]["audit"],
            timestamp=utc_now_iso(),
            actor=actor,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            detail=detail,
        )
        with open(self.audit_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry.to_dict(), sort_keys=True) + "\n")
        self.save()
        return entry

    def read_audit(self, limit: int | None = None) -> list[AuditEntry]:
        if not self.audit_path.exists():
            return []
        entries = []
        with open(self.audit_path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    entries.append(AuditEntry.from_dict(json.loads(line)))
        entries.sort(key=lambda e: e.seq)
        return entries[-limit:] if limit else entries
