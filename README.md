# ai-customer-success-agent

A production customer-success platform for a B2B SaaS company: account health
scoring, explainable churn-risk prediction, renewal forecasting, save plays
behind a human approval gate, QBR brief generation, and threshold alerting —
with an HTTP API, a light-theme admin console, and a CLI. **Standard library
only** — no third-party dependencies.

All demo data is fictional (the demo portfolio is "Meridian Cloud" with
invented companies and people).

## What it does

- **Account registry** — accounts with plan tier, ARR, start/renewal dates,
  seats, contacts, and CSM owner.
- **Health scoring** — a weighted 0–100 score from four signal groups (usage,
  support, billing, engagement), with a per-group breakdown and trend over
  time. Fewer than two signal groups present means an honest
  `insufficient_data` outcome, never a confident-looking guess.
- **Churn-risk prediction** — explainable tiers (low / medium / high /
  critical) with the top contributing signals listed for each at-risk account,
  plus rule-based escalations (repeated failed payments, sev-1 pile-ups, a
  renewal coming due while health is weak).
- **Renewal forecasting** — per-account renewal likelihood and ARR at risk,
  with a portfolio rollup (total ARR, weighted likelihood, ARR at risk by
  tier).
- **Save plays** — playbook recommendations per risk tier (executive check-in,
  training offer, discount review, …). Recommended only: **nothing is ever
  auto-executed** — every action sits behind an explicit human approval and
  is recorded in an append-only audit log.
- **QBR briefs** — per-account Markdown briefs (health, open risks, renewal,
  recommended plays, talking points).
- **Alerting** — threshold rules (health drop, critical risk, renewal soon)
  with immediate vs digest delivery and persisted cooldowns so the same
  alert does not re-fire.
- **Persistence** — atomic JSON state store + append-only JSONL audit log.
- **LLM summarisation** — behind a provider protocol; the default is a
  deterministic fake provider (no network, no keys). An OpenAI-compatible
  adapter exists behind environment variables only and is never called by
  default.

## Architecture

```
src/customer_success/
├── config.py      env-based config (CS_AGENT_*), kwargs win, validated
├── errors.py      typed errors (Config/NotFound/Validation/NotApproved/...)
├── models.py      dataclasses: Account, Signals, HealthSnapshot, Risk, ...
├── store.py       atomic JSON store + append-only JSONL audit log
├── health.py      weighted 0–100 scoring, per-group breakdown, trend
├── risk.py        explainable tiers + ranked contributing signals
├── renewals.py    likelihood + ARR at risk + portfolio rollup
├── plays.py       playbook recommendations + approve/reject/execute gate
├── briefs.py      QBR brief rendering (Markdown)
├── alerts.py      threshold rules, immediate/digest, persisted cooldowns
├── providers.py   Summariser protocol, FakeSummariser, OpenAI adapter
├── engine.py      orchestration: ingest -> score -> risk -> plays -> alerts
├── demo.py        fictional Meridian Cloud demo portfolio
├── api.py         stdlib http.server API (JSON) + admin console routes
├── console.py     single-page light-theme HTML console, no external assets
└── cli.py         register / ingest / health / risk / renewals / plays /
                   brief / alerts / approve / reject / execute / demo /
                   audit / serve
eval/golden_eval.py   10 hand-checked assertions against the demo portfolio
examples/demo.py      load the demo portfolio and print a summary
tests/                one unittest file per module (+ golden-eval runner)
```

Key design decisions:

- **Weights renormalise over present groups** — a missing signal group is
  excluded, not zero-filled, so partial data degrades gracefully.
- **Insufficient data is a first-class outcome** — health `None`, risk tier
  `unknown`, and the brief says so plainly.
- **Approval is a state machine, not a flag** — a play can only move
  `recommended -> approved -> executed` (or `-> rejected`); `execute` on
  anything else raises `NotApprovedError`. There is no auto-execution path.
- **Alert cooldowns are persisted** in the state store, so a restart does not
  re-fire yesterday's alerts.
- **No implicit writes** — state lives only in the `--data-dir` you pass
  (or `CS_AGENT_DATA_DIR`); nothing is written to the home directory.

## How to run

```bash
# Load the fictional demo portfolio and score it
PYTHONPATH=src python3 -m customer_success --data-dir /tmp/cs-demo demo

# Inspect one account
PYTHONPATH=src python3 -m customer_success --data-dir /tmp/cs-demo health acct-cascade
PYTHONPATH=src python3 -m customer_success --data-dir /tmp/cs-demo risk
PYTHONPATH=src python3 -m customer_success --data-dir /tmp/cs-demo renewals

# Approve and execute a save play (approval is mandatory)
PYTHONPATH=src python3 -m customer_success --data-dir /tmp/cs-demo plays list --status recommended
PYTHONPATH=src python3 -m customer_success --data-dir /tmp/cs-demo plays approve play-0001 --actor suresh
PYTHONPATH=src python3 -m customer_success --data-dir /tmp/cs-demo plays execute play-0001 --actor suresh

# QBR brief and alerts
PYTHONPATH=src python3 -m customer_success --data-dir /tmp/cs-demo brief acct-cascade
PYTHONPATH=src python3 -m customer_success --data-dir /tmp/cs-demo alerts list

# HTTP API + admin console on http://127.0.0.1:8765/
PYTHONPATH=src python3 -m customer_success --data-dir /tmp/cs-demo serve
```

Registering your own account and ingesting signals:

```bash
PYTHONPATH=src python3 -m customer_success --data-dir /tmp/cs-data register acct-9 "Test Co" \
  --plan growth --arr 30000 --start 2026-01-01 --renewal 2027-01-01 \
  --seats 10 --csm "Priya Nair" --contact "Dana:d@t.example:VP:champion"
# signals.json: {"account_id": "acct-9", "as_of": "2026-11-20",
#   "logins_per_seat_per_week": 5.0, "features_adopted": 8, "features_total": 10,
#   "seats_used": 9, "open_tickets": 0, "csat": 4.5, "overdue_invoices": 0,
#   "failed_payments": 0, "qbrs_attended": 4, "qbrs_total": 4, "champion_activity": 8.0}
PYTHONPATH=src python3 -m customer_success --data-dir /tmp/cs-data ingest signals.json
PYTHONPATH=src python3 -m customer_success --data-dir /tmp/cs-data refresh
```

## Demo portfolio

| Account | Plan | ARR | Health | Risk | Renewal likelihood |
|---|---|---|---|---|---|
| Northwind Retail Group | enterprise | $240,000 | 94.3 | low | 98% |
| Harbor Logistics | business | $96,000 | 59.3 | high | 45% |
| Cascade Analytics | growth | $54,000 | 16.8 | critical | 5% |
| Bluepeak Media | starter | $12,000 | insufficient data | unknown | 50% |

Portfolio: total ARR **$402,000**, ARR at risk **$114,900**, weighted renewal
likelihood **71.4%**.

## Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -t .
PYTHONPATH=src python3 eval/golden_eval.py
```

| Suite | Tests | Result |
|---|---|---|
| test_config | 9 | pass |
| test_errors | 3 | pass |
| test_models | 14 | pass |
| test_store | 13 | pass |
| test_health | 18 | pass |
| test_risk | 11 | pass |
| test_renewals | 9 | pass |
| test_plays | 12 | pass |
| test_briefs | 8 | pass |
| test_alerts | 12 | pass |
| test_providers | 7 | pass |
| test_engine | 7 | pass |
| test_demo | 4 | pass |
| test_api | 13 | pass |
| test_cli | 8 | pass |
| test_console | 3 | pass |
| test_eval (golden eval runner) | 1 | pass |
| **Total** | **152** | **all pass** |

Golden eval (`eval/golden_eval.py`): **10/10 checks passed** — health math on
a known account (94.30), critical risk on a deteriorating account, low risk
on a healthy account, renewal ARR math ($402,000 / $114,900), approval gate
holds then applies with an audit entry, cooldown suppresses re-fire,
insufficient-data abstention, health-drop alert on deterioration, QBR brief
renders, plays match risk tier.

## Configuration

Environment variables (all optional; explicit kwargs/CLI flags win):

| Variable | Default | Meaning |
|---|---|---|
| `CS_AGENT_DATA_DIR` | _(required)_ | state directory |
| `CS_AGENT_WEIGHT_USAGE` / `_SUPPORT` / `_BILLING` / `_ENGAGEMENT` | 0.35 / 0.25 / 0.20 / 0.20 | health group weights |
| `CS_AGENT_MIN_SIGNAL_GROUPS` | 2 | groups needed for a score |
| `CS_AGENT_HEALTH_DROP_THRESHOLD` | 10.0 | points lost to fire `health_drop` |
| `CS_AGENT_RENEWAL_SOON_DAYS` | 30 | renewal window for `renewal_soon` |
| `CS_AGENT_ALERT_COOLDOWN_HOURS` | 24 | per-rule/per-account cooldown |
| `CS_AGENT_LLM_API_KEY` / `CS_AGENT_LLM_BASE_URL` / `CS_AGENT_LLM_MODEL` | _(unset)_ | opt-in OpenAI-compatible summariser |

## Limitations

- Health and risk scores are transparent weighted heuristics, not a trained
  model — they are explainable by design, and the weights are configurable.
- The OpenAI-compatible summariser is a thin adapter; no retries or
  streaming, and it is never used unless explicitly wired in.
- The API has no authentication — run it on localhost behind your own
  perimeter, as the default `127.0.0.1` binding does.

## License

MIT — see [LICENSE](LICENSE).
