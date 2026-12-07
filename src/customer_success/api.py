"""Stdlib-only HTTP API + admin console.

Endpoints (JSON unless noted):
  GET  /                  admin console (HTML)
  GET  /api/accounts      per-account health/risk/renewal summary
  GET  /api/accounts/<id> one account summary
  GET  /api/at-risk       high/critical accounts, worst first
  GET  /api/portfolio     renewal portfolio rollup
  GET  /api/plays?status= recommended/approved/...
  POST /api/plays/<id>/approve   {"actor": ...}
  POST /api/plays/<id>/reject    {"actor": ..., "reason": ...}
  POST /api/plays/<id>/execute   {"actor": ...}  (approved only)
  GET  /api/alerts?status=fired
  POST /api/alerts/<id>/acknowledge {"actor": ...}
  POST /api/digest        flush digest alerts
  POST /api/refresh       recompute scores + alerts
  GET  /api/brief/<id>    QBR brief (Markdown, text/plain)
  GET  /api/audit?limit=N append-only audit entries
"""

from __future__ import annotations

import json
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import alerts as alerting
from . import plays as playbook
from .briefs import generate_brief
from .config import Config
from .console import render_console
from .engine import Engine
from .errors import CustomerSuccessError
from .renewals import forecast_renewal
from .store import Store


def account_summary(engine: Engine, account_id: str) -> dict:
    account = engine.store.get_account(account_id)
    health = engine.store.latest_health(account_id)
    risk = engine.store.latest_risk(account_id)
    signals = engine.store.latest_signals(account_id)
    forecast = forecast_renewal(account, risk, signals, engine.config, date.today())
    return {
        "id": account.id,
        "name": account.name,
        "plan_tier": account.plan_tier,
        "arr": account.arr,
        "csm_owner": account.csm_owner,
        "renewal_date": account.renewal_date,
        "days_to_renewal": forecast.days_to_renewal,
        "health": health.score if health else None,
        "health_status": health.status if health else "no_data",
        "health_breakdown": health.breakdown if health else {},
        "health_trend": health.trend if health else None,
        "risk_tier": risk.tier if risk else "unknown",
        "risk_score": risk.risk_score if risk else None,
        "top_contributors": risk.contributors[:3] if risk else [],
        "likelihood": forecast.likelihood,
        "arr_at_risk": forecast.arr_at_risk,
    }


def make_handler(engine: Engine):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # keep test output clean
            pass

        # -- helpers -------------------------------------------------
        def _send_json(self, status: int, payload) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_text(self, status: int, text: str, ctype: str = "text/plain") -> None:
            body = text.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if not length:
                return {}
            return json.loads(self.rfile.read(length).decode("utf-8") or "{}")

        # -- routing -------------------------------------------------
        def do_GET(self):
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            try:
                if parsed.path == "/":
                    self._send_text(200, render_console(), "text/html; charset=utf-8")
                elif parsed.path == "/api/accounts":
                    self._send_json(200, [account_summary(engine, a.id)
                                          for a in engine.store.list_accounts()])
                elif parsed.path.startswith("/api/accounts/"):
                    account_id = parsed.path.split("/")[-1]
                    self._send_json(200, account_summary(engine, account_id))
                elif parsed.path == "/api/at-risk":
                    self._send_json(200, [
                        {"account_id": r["account"].id,
                         "account_name": r["account"].name,
                         "tier": r["risk"].tier,
                         "risk_score": r["risk"].risk_score,
                         "top_contributor": (r["risk"].contributors[0]["detail"]
                                             if r["risk"].contributors else None)}
                        for r in engine.at_risk_accounts()])
                elif parsed.path == "/api/portfolio":
                    self._send_json(200, engine.portfolio())
                elif parsed.path == "/api/plays":
                    status = query.get("status", [None])[0]
                    self._send_json(200, [p.to_dict() for p in
                                          engine.store.list_plays(status=status)])
                elif parsed.path == "/api/alerts":
                    status = query.get("status", [None])[0]
                    self._send_json(200, [a.to_dict() for a in
                                          engine.store.list_alerts(status=status)])
                elif parsed.path.startswith("/api/brief/"):
                    account_id = parsed.path.split("/")[-1]
                    brief = generate_brief(engine.store, account_id, engine.config,
                                           summariser=engine.summariser)
                    self._send_text(200, brief, "text/markdown; charset=utf-8")
                elif parsed.path == "/api/audit":
                    limit = int(query.get("limit", ["50"])[0])
                    self._send_json(200, [e.to_dict() for e in
                                          engine.store.read_audit(limit=limit)])
                else:
                    self._send_json(404, {"error": "not found"})
            except CustomerSuccessError as exc:
                self._send_json(400, {"error": str(exc)})
            except Exception as exc:  # pragma: no cover - defensive
                self._send_json(500, {"error": f"internal error: {exc}"})

        def do_POST(self):
            parsed = urlparse(self.path)
            try:
                body = self._read_json()
                actor = body.get("actor", "api")
                if parsed.path == "/api/refresh":
                    result = engine.refresh_all(actor=actor)
                    self._send_json(200, {
                        "accounts_scored": len(result["accounts"]),
                        "alerts_fired": [a.to_dict() for a in result["alerts_fired"]]})
                elif parsed.path == "/api/digest":
                    self._send_json(200, {"digested": len(alerting.flush_digest(
                        engine.store, actor=actor))})
                elif parsed.path.startswith("/api/plays/") and parsed.path.endswith("/approve"):
                    play_id = parsed.path.split("/")[3]
                    self._send_json(200, playbook.approve_play(
                        engine.store, play_id, actor).to_dict())
                elif parsed.path.startswith("/api/plays/") and parsed.path.endswith("/reject"):
                    play_id = parsed.path.split("/")[3]
                    self._send_json(200, playbook.reject_play(
                        engine.store, play_id, actor,
                        reason=body.get("reason", "")).to_dict())
                elif parsed.path.startswith("/api/plays/") and parsed.path.endswith("/execute"):
                    play_id = parsed.path.split("/")[3]
                    self._send_json(200, playbook.execute_play(
                        engine.store, play_id, actor).to_dict())
                elif parsed.path.startswith("/api/alerts/") and parsed.path.endswith("/acknowledge"):
                    alert_id = parsed.path.split("/")[3]
                    self._send_json(200, alerting.acknowledge_alert(
                        engine.store, alert_id, actor).to_dict())
                else:
                    self._send_json(404, {"error": "not found"})
            except CustomerSuccessError as exc:
                self._send_json(400, {"error": str(exc)})
            except Exception as exc:  # pragma: no cover - defensive
                self._send_json(500, {"error": f"internal error: {exc}"})

    return Handler


def serve(engine: Engine, host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), make_handler(engine))
    print(f"Customer Success console at http://{host}:{port}/ (Ctrl-C to stop)")
    server.serve_forever()
    return server
