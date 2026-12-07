"""Configuration for ai-customer-success-agent.

Explicit keyword arguments win over environment variables, which win over
defaults. The agent never writes outside the configured ``data_dir``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass
class Config:
    """Runtime configuration for the customer-success engine."""

    # Where state lives. Must be passed explicitly (CLI --data-dir) or set
    # via CS_AGENT_DATA_DIR; there is no implicit home-directory default.
    data_dir: str = ""

    # Health-score group weights (renormalised over groups actually present).
    weight_usage: float = 0.35
    weight_support: float = 0.25
    weight_billing: float = 0.20
    weight_engagement: float = 0.20

    # A health score needs at least this many signal groups present; fewer
    # means an honest "insufficient data" outcome instead of a guess.
    min_signal_groups: int = 2

    # Risk-tier cutoffs on the 0-100 health score.
    tier_low_min: float = 75.0
    tier_medium_min: float = 60.0
    tier_high_min: float = 45.0

    # Alert thresholds.
    health_drop_threshold: float = 10.0  # points lost since last snapshot
    renewal_soon_days: int = 30
    alert_cooldown_hours: int = 24

    # Renewal likelihood base per risk tier (overridden by adjustments).
    likelihood_low: float = 0.95
    likelihood_medium: float = 0.85
    likelihood_high: float = 0.60
    likelihood_critical: float = 0.35
    likelihood_unknown: float = 0.50

    # LLM summariser: only used when CS_AGENT_LLM_API_KEY is set AND the
    # caller opts in; the default path is the deterministic fake provider.
    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: int = 30

    @classmethod
    def from_env(cls, **overrides) -> "Config":
        """Build a config from env vars, with explicit kwargs winning."""
        values = {
            "data_dir": os.environ.get("CS_AGENT_DATA_DIR", ""),
            "weight_usage": _env_float("CS_AGENT_WEIGHT_USAGE", 0.35),
            "weight_support": _env_float("CS_AGENT_WEIGHT_SUPPORT", 0.25),
            "weight_billing": _env_float("CS_AGENT_WEIGHT_BILLING", 0.20),
            "weight_engagement": _env_float("CS_AGENT_WEIGHT_ENGAGEMENT", 0.20),
            "min_signal_groups": _env_int("CS_AGENT_MIN_SIGNAL_GROUPS", 2),
            "health_drop_threshold": _env_float("CS_AGENT_HEALTH_DROP_THRESHOLD", 10.0),
            "renewal_soon_days": _env_int("CS_AGENT_RENEWAL_SOON_DAYS", 30),
            "alert_cooldown_hours": _env_int("CS_AGENT_ALERT_COOLDOWN_HOURS", 24),
            "llm_api_key": os.environ.get("CS_AGENT_LLM_API_KEY", ""),
            "llm_base_url": os.environ.get("CS_AGENT_LLM_BASE_URL", "https://api.openai.com/v1"),
            "llm_model": os.environ.get("CS_AGENT_LLM_MODEL", "gpt-4o-mini"),
            "llm_timeout_seconds": _env_int("CS_AGENT_LLM_TIMEOUT_SECONDS", 30),
        }
        values.update({k: v for k, v in overrides.items() if v is not None})
        return cls(**values)

    def validate(self) -> None:
        """Raise ConfigError on nonsensical configuration."""
        from .errors import ConfigError

        weights = (
            self.weight_usage,
            self.weight_support,
            self.weight_billing,
            self.weight_engagement,
        )
        if any(w < 0 for w in weights) or sum(weights) <= 0:
            raise ConfigError("health weights must be non-negative and sum > 0")
        if not 1 <= self.min_signal_groups <= 4:
            raise ConfigError("min_signal_groups must be between 1 and 4")
        if not (0 < self.tier_high_min < self.tier_medium_min < self.tier_low_min <= 100):
            raise ConfigError("risk tier cutoffs must be strictly increasing")
        if self.alert_cooldown_hours < 0:
            raise ConfigError("alert_cooldown_hours must be >= 0")
        if self.renewal_soon_days < 0:
            raise ConfigError("renewal_soon_days must be >= 0")
