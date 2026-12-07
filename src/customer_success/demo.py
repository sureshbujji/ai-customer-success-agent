"""Demo data: a fictional B2B SaaS portfolio for Meridian Cloud.

Every company, person, and number here is invented for demonstration.
Meridian Cloud is a fictional product; no real customers are represented.
"""

from __future__ import annotations

from .config import Config
from .engine import Engine
from .models import Account, Contact, Signals
from .store import Store

DEMO_ACCOUNTS: list[dict] = [
    {
        "id": "acct-northwind",
        "name": "Northwind Retail Group",
        "plan_tier": "enterprise",
        "arr": 240000.0,
        "start_date": "2024-02-01",
        "renewal_date": "2027-02-01",
        "seats_purchased": 120,
        "csm_owner": "Priya Nair",
        "contacts": [
            {"name": "Dana Whitfield", "email": "dana@northwind.example",
             "role": "VP Operations", "is_champion": True},
            {"name": "Tom Okafor", "email": "tom@northwind.example",
             "role": "IT Admin", "is_champion": False},
        ],
        "signals": {
            "as_of": "2026-11-20",
            "logins_per_seat_per_week": 6.2,
            "features_adopted": 9, "features_total": 10,
            "seats_used": 112,
            "open_tickets": 1, "sev1_open": 0, "sev2_open": 0,
            "csat": 4.7,
            "overdue_invoices": 0, "failed_payments": 0,
            "qbrs_attended": 4, "qbrs_total": 4,
            "champion_activity": 8.5,
        },
    },
    {
        "id": "acct-harbor",
        "name": "Harbor Logistics",
        "plan_tier": "business",
        "arr": 96000.0,
        "start_date": "2024-06-15",
        "renewal_date": "2027-06-15",
        "seats_purchased": 45,
        "csm_owner": "Marcus Webb",
        "contacts": [
            {"name": "Lena Fischer", "email": "lena@harbor.example",
             "role": "Head of Ops", "is_champion": True},
        ],
        "signals": {
            "as_of": "2026-11-20",
            "logins_per_seat_per_week": 3.1,
            "features_adopted": 5, "features_total": 10,
            "seats_used": 28,
            "open_tickets": 4, "sev1_open": 0, "sev2_open": 2,
            "csat": 3.8,
            "overdue_invoices": 1, "failed_payments": 0,
            "qbrs_attended": 2, "qbrs_total": 4,
            "champion_activity": 5.0,
        },
    },
    {
        "id": "acct-cascade",
        "name": "Cascade Analytics",
        "plan_tier": "growth",
        "arr": 54000.0,
        "start_date": "2025-01-10",
        "renewal_date": "2026-12-15",
        "seats_purchased": 25,
        "csm_owner": "Priya Nair",
        "contacts": [
            {"name": "Jonah Reyes", "email": "jonah@cascade.example",
             "role": "Data Lead", "is_champion": False},
        ],
        "signals": {
            "as_of": "2026-11-20",
            "logins_per_seat_per_week": 1.2,
            "features_adopted": 2, "features_total": 10,
            "seats_used": 9,
            "open_tickets": 7, "sev1_open": 2, "sev2_open": 3,
            "csat": 2.4,
            "overdue_invoices": 2, "failed_payments": 2,
            "qbrs_attended": 0, "qbrs_total": 4,
            "champion_activity": 1.5,
        },
    },
    {
        "id": "acct-bluepeak",
        "name": "Bluepeak Media",
        "plan_tier": "starter",
        "arr": 12000.0,
        "start_date": "2026-09-01",
        "renewal_date": "2027-09-01",
        "seats_purchased": 5,
        "csm_owner": "Marcus Webb",
        "contacts": [
            {"name": "Ava Lindqvist", "email": "ava@bluepeak.example",
             "role": "Founder", "is_champion": True},
        ],
        # Deliberately thin: only usage signals, to exercise the
        # insufficient-data path honestly.
        "signals": {
            "as_of": "2026-11-20",
            "logins_per_seat_per_week": 4.0,
            "features_adopted": 3, "features_total": 10,
            "seats_used": 4,
        },
    },
]


def load_demo(store: Store, config: Config, actor: str = "demo") -> Engine:
    """Register the demo portfolio and score every account once."""
    engine = Engine(store, config)
    for spec in DEMO_ACCOUNTS:
        spec = dict(spec)
        signals_spec = spec.pop("signals")
        contacts = [Contact(**c) for c in spec.pop("contacts")]
        account = Account(contacts=contacts, **spec)
        engine.register_account(account, actor=actor)
        engine.ingest_signals(Signals(account_id=account.id, **signals_spec), actor=actor)
    engine.refresh_all(actor=actor)
    return engine
