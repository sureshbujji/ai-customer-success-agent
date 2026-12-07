"""CLI for ai-customer-success-agent.

Usage examples (run from the project root with PYTHONPATH=src):
  python -m customer_success --data-dir /tmp/cs-demo demo
  python -m customer_success --data-dir /tmp/cs-demo health acct-cascade
  python -m customer_success --data-dir /tmp/cs-demo plays list --status recommended
  python -m customer_success --data-dir /tmp/cs-demo plays approve play-0001 --actor suresh
  python -m customer_success --data-dir /tmp/cs-demo brief acct-cascade
  python -m customer_success --data-dir /tmp/cs-demo serve --port 8765
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import plays as playbook
from .alerts import acknowledge_alert, evaluate_alerts, flush_digest
from .api import serve
from .briefs import generate_brief
from .config import Config
from .demo import load_demo
from .engine import Engine
from .errors import CustomerSuccessError
from .models import Account, Contact, Signals
from .store import Store


def _build_engine(args) -> Engine:
    config = Config.from_env(data_dir=args.data_dir)
    config.validate()
    if not config.data_dir:
        raise CustomerSuccessError(
            "a data directory is required: pass --data-dir or set CS_AGENT_DATA_DIR")
    return Engine(Store(config.data_dir), config)


def _print_json(payload) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True, default=str))


# -- subcommands -------------------------------------------------------
def cmd_register(args, engine: Engine) -> int:
    contacts = []
    for raw in args.contact or []:
        parts = raw.split(":")
        contacts.append(Contact(name=parts[0], email=parts[1] if len(parts) > 1 else "",
                                role=parts[2] if len(parts) > 2 else "",
                                is_champion=len(parts) > 3 and parts[3].lower() == "champion"))
    account = Account(
        id=args.id, name=args.name, plan_tier=args.plan, arr=args.arr,
        start_date=args.start, renewal_date=args.renewal,
        seats_purchased=args.seats, csm_owner=args.csm, contacts=contacts)
    engine.register_account(account, actor=args.actor)
    print(f"registered {account.id} ({account.name}, {account.plan_tier}, "
          f"ARR ${account.arr:,.0f})")
    return 0


def cmd_ingest(args, engine: Engine) -> int:
    payload = json.loads(Path(args.file).read_text(encoding="utf-8"))
    signals = Signals.from_dict(payload)
    engine.ingest_signals(signals, actor=args.actor)
    print(f"ingested signals for {signals.account_id} as of {signals.as_of}")
    return 0


def cmd_refresh(args, engine: Engine) -> int:
    result = engine.refresh_all(actor=args.actor)
    for account_id, r in result["accounts"].items():
        health = r["health"]
        score = f"{health.score:.1f}" if health.score is not None else "insufficient data"
        print(f"{account_id}: health {score} · risk {r['risk'].tier} · "
              f"renewal likelihood {r['forecast'].likelihood:.0%} · "
              f"{len(r['plays'])} new play(s)")
    for alert in result["alerts_fired"]:
        print(f"ALERT [{alert.severity}] {alert.message}")
    return 0


def cmd_health(args, engine: Engine) -> int:
    result = engine.score_account(args.account, actor=args.actor)
    health, risk = result["health"], result["risk"]
    if health.score is None:
        print(f"{args.account}: health unavailable — insufficient data "
              f"(groups present: {', '.join(health.groups_present) or 'none'})")
    else:
        print(f"{args.account}: health {health.score:.1f}/100 "
              f"(trend {health.trend:+.1f})" if health.trend is not None
              else f"{args.account}: health {health.score:.1f}/100")
        for group, sub in sorted(health.breakdown.items()):
            print(f"  {group}: {sub:.1f}")
    print(f"risk: {risk.tier}" + (f" ({risk.reason})" if risk.reason else ""))
    for c in risk.contributors[:5]:
        print(f"  driver: {c['signal']} {c['impact']:+.1f} — {c['detail']}")
    return 0


def cmd_risk(args, engine: Engine) -> int:
    for row in engine.at_risk_accounts():
        risk, health = row["risk"], row["health"]
        score = f"{health.score:.1f}" if health and health.score is not None else "n/a"
        top = risk.contributors[0]["detail"] if risk.contributors else "—"
        print(f"{row['account'].id} ({row['account'].name}): {risk.tier} "
              f"· health {score} · top driver: {top}")
    return 0


def cmd_renewals(args, engine: Engine) -> int:
    rollup = engine.portfolio()
    print(f"portfolio: {rollup['accounts']} accounts · total ARR "
          f"${rollup['total_arr']:,.0f} · ARR at risk ${rollup['total_arr_at_risk']:,.0f} "
          f"· weighted likelihood {rollup['weighted_renewal_likelihood']:.1%}")
    for account in engine.store.list_accounts():
        from datetime import date
        from .renewals import forecast_renewal
        f = forecast_renewal(account, engine.store.latest_risk(account.id),
                             engine.store.latest_signals(account.id),
                             engine.config, date.today())
        print(f"  {account.id}: renews {f.renewal_date} ({f.days_to_renewal}d) · "
              f"likelihood {f.likelihood:.0%} · ARR at risk ${f.arr_at_risk:,.0f}")
    return 0


def cmd_plays(args, engine: Engine) -> int:
    if args.plays_cmd == "list":
        plays = engine.store.list_plays(account_id=args.account, status=args.status)
        if not plays:
            print("no plays match")
            return 0
        for p in plays:
            print(f"{p.id} [{p.status}] {p.title} — {p.account_id} "
                  f"(trigger: {p.tier_trigger})")
        return 0
    if args.plays_cmd == "approve":
        play = playbook.approve_play(engine.store, args.play_id, args.actor)
        print(f"approved {play.id}: {play.title}")
        return 0
    if args.plays_cmd == "reject":
        play = playbook.reject_play(engine.store, args.play_id, args.actor,
                                    reason=args.reason or "")
        print(f"rejected {play.id}: {play.title}")
        return 0
    if args.plays_cmd == "execute":
        play = playbook.execute_play(engine.store, args.play_id, args.actor)
        print(f"executed {play.id}: {play.title}")
        return 0
    return 2


def cmd_brief(args, engine: Engine) -> int:
    brief = generate_brief(engine.store, args.account, engine.config,
                           summariser=engine.summariser)
    if args.output:
        Path(args.output).write_text(brief, encoding="utf-8")
        print(f"brief written to {args.output}")
    else:
        print(brief)
    return 0


def cmd_alerts(args, engine: Engine) -> int:
    if args.alerts_cmd == "list":
        alerts = engine.store.list_alerts(status=args.status)
        if not alerts:
            print("no alerts match")
            return 0
        for a in alerts:
            print(f"{a.id} [{a.severity}/{a.delivery}/{a.status}] {a.rule} — "
                  f"{a.account_id}: {a.message}")
        return 0
    if args.alerts_cmd == "evaluate":
        fired = evaluate_alerts(engine.store, engine.config, actor=args.actor)
        print(f"{len(fired)} alert(s) fired")
        for a in fired:
            print(f"  [{a.severity}] {a.message}")
        return 0
    if args.alerts_cmd == "digest":
        digested = flush_digest(engine.store, actor=args.actor)
        print(f"digested {len(digested)} alert(s)")
        return 0
    if args.alerts_cmd == "acknowledge":
        alert = acknowledge_alert(engine.store, args.alert_id, args.actor)
        print(f"acknowledged {alert.id}: {alert.message}")
        return 0
    return 2


def cmd_audit(args, engine: Engine) -> int:
    for entry in engine.store.read_audit(limit=args.limit):
        print(f"#{entry.seq} {entry.timestamp} {entry.actor} {entry.action} "
              f"{entry.entity_type}:{entry.entity_id} {entry.detail}")
    return 0


def cmd_demo(args, engine: Engine) -> int:
    load_demo(engine.store, engine.config, actor=args.actor)
    print("demo portfolio loaded (fictional Meridian Cloud accounts)")
    # load_demo already scored every account; report that pass, do not
    # re-score (a second refresh would report 0 new plays by design).
    for account in engine.store.list_accounts():
        health = engine.store.latest_health(account.id)
        risk = engine.store.latest_risk(account.id)
        plays = engine.store.list_plays(account_id=account.id, status="recommended")
        score = f"{health.score:.1f}" if health and health.score is not None \
            else "insufficient data"
        print(f"{account.id}: health {score} · risk {risk.tier if risk else 'unknown'} · "
              f"{len(plays)} recommended play(s)")
    return 0


def cmd_serve(args, engine: Engine) -> int:
    serve(engine, host=args.host, port=args.port)
    return 0


# -- parser ------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="customer-success-agent",
        description="Production customer-success platform for B2B SaaS.")
    parser.add_argument("--data-dir", default=None,
                        help="state directory (or CS_AGENT_DATA_DIR)")
    parser.add_argument("--actor", default="cli",
                        help="actor name recorded in the audit log")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("register", help="register an account")
    p.add_argument("id"); p.add_argument("name"); p.add_argument("--plan", required=True,
                   choices=["starter", "growth", "business", "enterprise"])
    p.add_argument("--arr", type=float, required=True)
    p.add_argument("--start", required=True); p.add_argument("--renewal", required=True)
    p.add_argument("--seats", type=int, required=True)
    p.add_argument("--csm", required=True)
    p.add_argument("--contact", action="append",
                   help="name:email:role[:champion], repeatable")
    p.set_defaults(func=cmd_register)

    p = sub.add_parser("ingest", help="ingest a signals JSON file")
    p.add_argument("file")
    p.set_defaults(func=cmd_ingest)

    p = sub.add_parser("refresh", help="score all accounts + evaluate alerts")
    p.set_defaults(func=cmd_refresh)

    p = sub.add_parser("health", help="score one account and show the breakdown")
    p.add_argument("account")
    p.set_defaults(func=cmd_health)

    p = sub.add_parser("risk", help="list high/critical-risk accounts")
    p.set_defaults(func=cmd_risk)

    p = sub.add_parser("renewals", help="renewal forecast + portfolio rollup")
    p.set_defaults(func=cmd_renewals)

    p = sub.add_parser("plays", help="save-play recommendations and approvals")
    pp = p.add_subparsers(dest="plays_cmd", required=True)
    q = pp.add_parser("list"); q.add_argument("--account"); q.add_argument("--status")
    q = pp.add_parser("approve"); q.add_argument("play_id")
    q = pp.add_parser("reject"); q.add_argument("play_id"); q.add_argument("--reason", default="")
    q = pp.add_parser("execute"); q.add_argument("play_id")
    p.set_defaults(func=cmd_plays)

    p = sub.add_parser("brief", help="generate a QBR brief for an account")
    p.add_argument("account"); p.add_argument("--output")
    p.set_defaults(func=cmd_brief)

    p = sub.add_parser("alerts", help="alert rules and delivery")
    pp = p.add_subparsers(dest="alerts_cmd", required=True)
    q = pp.add_parser("list"); q.add_argument("--status")
    pp.add_parser("evaluate")
    pp.add_parser("digest")
    q = pp.add_parser("acknowledge"); q.add_argument("alert_id")
    p.set_defaults(func=cmd_alerts)

    p = sub.add_parser("audit", help="show the append-only audit log")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_audit)

    p = sub.add_parser("demo", help="load the fictional demo portfolio")
    p.set_defaults(func=cmd_demo)

    p = sub.add_parser("serve", help="serve the HTTP API + admin console")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.set_defaults(func=cmd_serve)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        engine = _build_engine(args)
    except CustomerSuccessError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    try:
        return args.func(args, engine)
    except CustomerSuccessError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
