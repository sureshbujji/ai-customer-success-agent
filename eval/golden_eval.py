"""Golden eval for ai-customer-success-agent.

Ten hand-checked assertions against the fictional Meridian Cloud demo
portfolio. Run from the project root:

    PYTHONPATH=src python3 eval/golden_eval.py

Exit code 0 means every assertion passed.
"""

from __future__ import annotations

import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from customer_success.alerts import evaluate_alerts  # noqa: E402
from customer_success.briefs import generate_brief  # noqa: E402
from customer_success.config import Config  # noqa: E402
from customer_success.demo import load_demo  # noqa: E402
from customer_success.engine import Engine  # noqa: E402
from customer_success.errors import NotApprovedError  # noqa: E402
from customer_success.models import Signals  # noqa: E402
from customer_success.plays import approve_play, execute_play  # noqa: E402
from customer_success.store import Store  # noqa: E402

CHECKS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    CHECKS.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f" — {detail}" if detail else ""))


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        config = Config.from_env(data_dir=tmp)
        store = Store(tmp)
        engine = load_demo(store, config)

        # 1. Health math on a known healthy account (hand-computed).
        # usage (100+90+93.33)/3=94.44; support (88+94)/2=91; billing 100;
        # engagement (100+85)/2=92.5 -> 94.44*.35+91*.25+100*.2+92.5*.2=94.30
        health = store.latest_health("acct-northwind")
        check("health math on known account",
              health is not None and health.score is not None
              and abs(health.score - 94.30) < 0.01,
              f"Northwind health={health.score if health else None} (expected 94.30)")

        # 2. Risk fires critical on a deteriorating account.
        risk = store.latest_risk("acct-cascade")
        check("risk fires critical on deteriorating account",
              risk is not None and risk.tier == "critical",
              f"Cascade tier={risk.tier if risk else None}")

        # 3. Risk stays quiet (low) on a healthy account.
        risk_nw = store.latest_risk("acct-northwind")
        check("risk stays low on healthy account",
              risk_nw is not None and risk_nw.tier == "low",
              f"Northwind tier={risk_nw.tier if risk_nw else None}")

        # 4. Renewal ARR math: total ARR 402,000; at-risk 114,900
        # (Northwind 4,800 + Harbor 52,800 + Cascade 51,300 + Bluepeak 6,000).
        rollup = engine.portfolio()
        check("renewal ARR math",
              rollup["total_arr"] == 402000.0
              and abs(rollup["total_arr_at_risk"] - 114900.0) < 0.01,
              f"total={rollup['total_arr']} at_risk={rollup['total_arr_at_risk']}")

        # 5. Approval gate holds, then applies, with an audit entry.
        plays = store.list_plays(account_id="acct-cascade", status="recommended")
        discount = next((p for p in plays if p.play_type == "discount_review"), None)
        gate_held = False
        if discount is not None:
            try:
                execute_play(store, discount.id, "eval")
            except NotApprovedError:
                gate_held = True
            approve_play(store, discount.id, "eval")
            executed = execute_play(store, discount.id, "eval")
            gate_applied = executed.status == "executed"
        else:
            gate_applied = False
        audit = store.read_audit()
        actions = {e.action for e in audit}
        check("approval gate holds then applies with audit entry",
              gate_held and gate_applied
              and "play_approved" in actions and "play_executed" in actions,
              f"held={gate_held} applied={gate_applied}")

        # 6. Cooldown suppresses alert re-fire. Clear the cooldowns left
        # over from the demo load so the first run genuinely fires.
        store.clear_cooldowns()
        first = evaluate_alerts(store, config, actor="eval")
        second = evaluate_alerts(store, config, actor="eval")
        check("cooldown suppresses alert re-fire",
              len(first) > 0 and len(second) == 0,
              f"first run fired {len(first)}, second run fired {len(second)}")

        # 7. Insufficient-data abstention for the thin account.
        blue_health = store.latest_health("acct-bluepeak")
        blue_risk = store.latest_risk("acct-bluepeak")
        check("insufficient-data abstention",
              blue_health is not None and blue_health.score is None
              and blue_health.status == "insufficient_data"
              and blue_risk is not None and blue_risk.tier == "unknown",
              f"Bluepeak health={blue_health.score if blue_health else None} "
              f"tier={blue_risk.tier if blue_risk else None}")

        # 8. Save plays recommended for the critical account only.
        # (Checked before the Northwind degradation below, which would
        # legitimately move Northwind to critical and change its plays.)
        crit_plays = {p.play_type for p in
                      store.list_plays(account_id="acct-cascade")}
        healthy_plays = {p.play_type for p in
                         store.list_plays(account_id="acct-northwind")}
        check("plays match risk tier",
              "discount_review" in crit_plays
              and "discount_review" not in healthy_plays
              and "expansion_review" in healthy_plays,
              f"cascade={sorted(crit_plays)} northwind={sorted(healthy_plays)}")

        # 9. Health-drop alert fires when a healthy account deteriorates.
        engine.ingest_signals(Signals(
            account_id="acct-northwind", as_of="2026-11-21",
            logins_per_seat_per_week=0.5, features_adopted=2, features_total=10,
            seats_used=40, open_tickets=8, sev1_open=1, sev2_open=2, csat=2.0,
            overdue_invoices=1, failed_payments=0, qbrs_attended=1, qbrs_total=4,
            champion_activity=2.0), actor="eval")
        # Expire the cooldown by clearing it so the drop rule can fire.
        store.clear_cooldowns(rule="health_drop", account_id="acct-northwind")
        engine.score_account("acct-northwind", actor="eval")
        fired = evaluate_alerts(store, config, actor="eval")
        drop_fired = any(a.rule == "health_drop" and a.account_id == "acct-northwind"
                         for a in fired)
        check("health-drop alert fires on deterioration",
              drop_fired, f"fired rules: {[a.rule for a in fired]}")

        # 10. QBR brief renders with account facts and risk section.
        brief = generate_brief(store, "acct-cascade", config)
        check("QBR brief renders account facts",
              "Cascade Analytics" in brief and "Open risks" in brief
              and "critical" in brief.lower(),
              "brief contains name, risks, and tier")

    passed = sum(1 for _, ok, _ in CHECKS if ok)
    print(f"\n{passed}/{len(CHECKS)} golden checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
