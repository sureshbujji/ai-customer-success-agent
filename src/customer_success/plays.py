"""Save plays: playbook recommendations per risk tier.

Plays are *recommendations only*. Nothing here sends an email, offers a
discount, or touches a billing system — every commercial or outreach action
sits behind an explicit human approval, and every decision is recorded in
the append-only audit log.
"""

from __future__ import annotations

from .config import Config
from .errors import NotApprovedError, NotFoundError, ValidationError
from .models import Play, RiskAssessment, Signals
from .store import Store, utc_now_iso

# play_type -> (title, description, tiers it applies to)
PLAYBOOK: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "executive_check_in": (
        "Executive check-in",
        "CSM + exec sponsor call with the account's executive sponsor to "
        "re-anchor value and surface blockers.",
        ("high", "critical"),
    ),
    "training_offer": (
        "Targeted training offer",
        "Offer a hands-on training session on the least-adopted key "
        "features, led by the CSM.",
        ("medium", "high", "critical"),
    ),
    "success_plan": (
        "Joint success plan",
        "Draft a 90-day success plan with measurable outcomes and a "
        "monthly checkpoint with the champion.",
        ("medium", "high"),
    ),
    "support_swarm": (
        "Support swarm on open tickets",
        "Escalate the open sev-1/sev-2 ticket backlog to a support swarm "
        "with a named owner and daily updates.",
        ("high", "critical"),
    ),
    "discount_review": (
        "Commercial / discount review",
        "Route to commercial review: renewal discount or term flexibility. "
        "Requires finance sign-off before any offer is made.",
        ("critical",),
    ),
    "champion_enablement": (
        "Champion enablement",
        "Equip the internal champion with a value deck and ROI one-pager "
        "for their internal renewal case.",
        ("medium", "high"),
    ),
    "qbr_schedule": (
        "Schedule QBR",
        "Book the next quarterly business review and send the agenda "
        "built from this account's health brief.",
        ("low", "medium"),
    ),
    "expansion_review": (
        "Expansion review",
        "Healthy account: review seat utilisation and feature adoption "
        "for a right-sized expansion conversation.",
        ("low",),
    ),
}


def recommend_plays(risk: RiskAssessment, signals: Signals | None,
                    store: Store, config: Config, actor: str = "system") -> list[Play]:
    """Create play recommendations for an account's risk tier.

    Idempotent per tier assessment: already-recommended plays of the same
    type for the account are not duplicated.
    """
    existing = {p.play_type for p in store.list_plays(account_id=risk.account_id)}
    created: list[Play] = []
    for play_type, (title, description, tiers) in PLAYBOOK.items():
        if risk.tier not in tiers or play_type in existing:
            continue
        # Support swarm only makes sense when tickets are actually open.
        if play_type == "support_swarm" and signals is not None \
                and not (signals.open_tickets or 0):
            continue
        play = Play(
            id=store.next_play_id(),
            account_id=risk.account_id,
            play_type=play_type,
            title=title,
            description=description,
            tier_trigger=risk.tier,
            status="recommended",
            created_at=utc_now_iso(),
        )
        store.add_play(play)
        store.append_audit(actor, "play_recommended", "play", play.id,
                           f"{title} for {risk.account_id} (tier {risk.tier})")
        created.append(play)
    return created


def approve_play(store: Store, play_id: str, actor: str) -> Play:
    """Human approval gate: a play moves recommended -> approved."""
    play = store.get_play(play_id)
    if play.status != "recommended":
        raise ValidationError(
            f"play {play_id} is {play.status}; only recommended plays can be approved")
    play.status = "approved"
    play.decided_at = utc_now_iso()
    play.decided_by = actor
    store.update_play(play)
    store.append_audit(actor, "play_approved", "play", play.id,
                       f"{play.title} for {play.account_id}")
    return play


def reject_play(store: Store, play_id: str, actor: str, reason: str = "") -> Play:
    play = store.get_play(play_id)
    if play.status != "recommended":
        raise ValidationError(
            f"play {play_id} is {play.status}; only recommended plays can be rejected")
    play.status = "rejected"
    play.decided_at = utc_now_iso()
    play.decided_by = actor
    store.update_play(play)
    store.append_audit(actor, "play_rejected", "play", play.id,
                       f"{play.title} for {play.account_id}: {reason}")
    return play


def execute_play(store: Store, play_id: str, actor: str) -> Play:
    """Mark an approved play as executed.

    Raises NotApprovedError unless a human approved it first. There is no
    auto-execution path anywhere in this codebase.
    """
    play = store.get_play(play_id)
    if play.status != "approved":
        raise NotApprovedError(
            f"play {play_id} is {play.status}; only an approved play can be executed")
    play.status = "executed"
    store.update_play(play)
    store.append_audit(actor, "play_executed", "play", play.id,
                       f"{play.title} for {play.account_id}")
    return play
