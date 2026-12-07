"""Domain models for ai-customer-success-agent.

All models are plain dataclasses with ``to_dict`` / ``from_dict`` so the
JSON store can round-trip them without any third-party serialisation.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Optional

PLAN_TIERS = ("starter", "growth", "business", "enterprise")
RISK_TIERS = ("low", "medium", "high", "critical", "unknown")
PLAY_STATUSES = ("recommended", "approved", "rejected", "executed")
ALERT_DELIVERIES = ("immediate", "digest")


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


@dataclass
class Contact:
    name: str
    email: str
    role: str = ""
    is_champion: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Contact":
        return cls(
            name=data["name"],
            email=data["email"],
            role=data.get("role", ""),
            is_champion=bool(data.get("is_champion", False)),
        )


@dataclass
class Account:
    id: str
    name: str
    plan_tier: str
    arr: float
    start_date: str  # ISO date, e.g. "2025-03-01"
    renewal_date: str  # ISO date
    seats_purchased: int
    csm_owner: str
    contacts: list[Contact] = field(default_factory=list)
    created_at: str = ""

    def validate(self) -> None:
        from .errors import ValidationError

        if not self.id.strip():
            raise ValidationError("account id must not be empty")
        if self.plan_tier not in PLAN_TIERS:
            raise ValidationError(f"unknown plan tier: {self.plan_tier!r}")
        if self.arr < 0:
            raise ValidationError("ARR must be >= 0")
        if self.seats_purchased < 0:
            raise ValidationError("seats_purchased must be >= 0")

    def to_dict(self) -> dict:
        data = asdict(self)
        data["contacts"] = [c.to_dict() for c in self.contacts]
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Account":
        return cls(
            id=data["id"],
            name=data["name"],
            plan_tier=data["plan_tier"],
            arr=float(data["arr"]),
            start_date=data["start_date"],
            renewal_date=data["renewal_date"],
            seats_purchased=int(data["seats_purchased"]),
            csm_owner=data["csm_owner"],
            contacts=[Contact.from_dict(c) for c in data.get("contacts", [])],
            created_at=data.get("created_at", ""),
        )

    def has_champion(self) -> bool:
        return any(c.is_champion for c in self.contacts)


@dataclass
class Signals:
    """One observation of account health signals, as of a given date.

    Every field is optional: a partially-reported observation still counts
    for the groups it covers, and groups with no data are excluded from
    scoring rather than guessed at.
    """

    account_id: str
    as_of: str  # ISO date
    # Usage signals
    logins_per_seat_per_week: Optional[float] = None
    features_adopted: Optional[int] = None
    features_total: Optional[int] = None
    seats_used: Optional[int] = None
    # Support signals
    open_tickets: Optional[int] = None
    sev1_open: Optional[int] = None
    sev2_open: Optional[int] = None
    csat: Optional[float] = None  # 0-5 scale
    # Billing signals
    overdue_invoices: Optional[int] = None
    failed_payments: Optional[int] = None
    # Engagement signals
    qbrs_attended: Optional[int] = None
    qbrs_total: Optional[int] = None
    champion_activity: Optional[float] = None  # 0-10 scale

    def validate(self) -> None:
        from .errors import ValidationError

        if not self.account_id.strip():
            raise ValidationError("signals require an account_id")
        if self.csat is not None and not (0.0 <= self.csat <= 5.0):
            raise ValidationError("csat must be on a 0-5 scale")
        if self.champion_activity is not None and not (0.0 <= self.champion_activity <= 10.0):
            raise ValidationError("champion_activity must be on a 0-10 scale")
        for name in ("open_tickets", "sev1_open", "sev2_open", "overdue_invoices",
                     "failed_payments", "features_adopted", "features_total",
                     "seats_used", "qbrs_attended", "qbrs_total"):
            value = getattr(self, name)
            if value is not None and value < 0:
                raise ValidationError(f"{name} must be >= 0")
        if self.logins_per_seat_per_week is not None and self.logins_per_seat_per_week < 0:
            raise ValidationError("logins_per_seat_per_week must be >= 0")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Signals":
        return cls(**{k: data.get(k) for k in cls.__dataclass_fields__})


@dataclass
class HealthSnapshot:
    account_id: str
    as_of: str
    score: Optional[float]  # None when data is insufficient
    breakdown: dict[str, float]  # group -> 0-100 sub-score (present groups only)
    groups_present: list[str]
    status: str  # "ok" | "insufficient_data"
    trend: Optional[float] = None  # points vs previous snapshot, None if first

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "HealthSnapshot":
        return cls(**data)


@dataclass
class RiskAssessment:
    account_id: str
    as_of: str
    tier: str  # low | medium | high | critical | unknown
    risk_score: Optional[float]  # 0-100, None when data is insufficient
    contributors: list[dict]  # [{signal, impact, detail}] sorted by |impact| desc
    reason: str

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "RiskAssessment":
        return cls(**data)


@dataclass
class RenewalForecast:
    account_id: str
    renewal_date: str
    days_to_renewal: int
    likelihood: float  # 0-1
    arr: float
    arr_at_risk: float
    tier: str

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "RenewalForecast":
        return cls(**data)


@dataclass
class Play:
    """A save-play recommendation. Recommended only — never auto-executed.

    Status flow: recommended -> approved -> executed, or
    recommended -> rejected. Execution without approval is an error.
    """

    id: str
    account_id: str
    play_type: str
    title: str
    description: str
    tier_trigger: str
    status: str = "recommended"
    created_at: str = ""
    decided_at: str = ""
    decided_by: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Play":
        return cls(**data)


@dataclass
class Alert:
    id: str
    account_id: str
    rule: str  # health_drop | critical_risk | renewal_soon
    severity: str  # info | warning | critical
    message: str
    delivery: str  # immediate | digest
    created_at: str
    status: str = "fired"  # fired | acknowledged | digested

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Alert":
        return cls(**data)


@dataclass
class AuditEntry:
    """One append-only audit record. The log is never edited in place."""

    seq: int
    timestamp: str
    actor: str
    action: str
    entity_type: str
    entity_id: str
    detail: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "AuditEntry":
        return cls(**data)
