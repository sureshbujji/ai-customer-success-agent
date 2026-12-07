"""Light-theme admin console: single-page HTML, no external assets."""

from __future__ import annotations

CONSOLE_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Meridian Cloud — Customer Success Console</title>
<style>
  :root { color-scheme: light; }
  body { font-family: system-ui, -apple-system, sans-serif; background: #f7f8fa;
         color: #1a1d21; margin: 0; padding: 24px; }
  h1 { font-size: 22px; margin: 0 0 4px; }
  .sub { color: #5b6470; margin-bottom: 20px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
          gap: 12px; margin-bottom: 24px; }
  .card { background: #fff; border: 1px solid #e2e5ea; border-radius: 10px;
          padding: 14px 16px; }
  .card .label { font-size: 12px; text-transform: uppercase; letter-spacing: .04em;
                 color: #5b6470; }
  .card .value { font-size: 26px; font-weight: 700; margin-top: 4px; }
  table { width: 100%; border-collapse: collapse; background: #fff;
          border: 1px solid #e2e5ea; border-radius: 10px; overflow: hidden; }
  th, td { text-align: left; padding: 10px 12px; border-bottom: 1px solid #eef0f3;
           font-size: 14px; }
  th { background: #f0f2f5; font-size: 12px; text-transform: uppercase;
       letter-spacing: .04em; color: #5b6470; }
  .pill { display: inline-block; padding: 2px 10px; border-radius: 999px;
          font-size: 12px; font-weight: 600; }
  .low { background: #e6f4ea; color: #137333; }
  .medium { background: #fef7e0; color: #a15c07; }
  .high { background: #fce8e6; color: #a50e0e; }
  .critical { background: #a50e0e; color: #fff; }
  .unknown { background: #e8eaed; color: #5b6470; }
  .section { margin-bottom: 24px; }
  .section h2 { font-size: 16px; margin: 0 0 10px; }
  button { background: #1a73e8; color: #fff; border: none; border-radius: 6px;
           padding: 8px 14px; cursor: pointer; font-size: 14px; }
  button:hover { background: #1765cc; }
  #log { white-space: pre-wrap; background: #fff; border: 1px solid #e2e5ea;
         border-radius: 10px; padding: 12px; font-size: 13px; min-height: 60px; }
</style>
</head>
<body>
<h1>Customer Success Console</h1>
<div class="sub">Meridian Cloud — demo portfolio &middot; all data fictional</div>
<div class="grid" id="stats"></div>
<div class="section">
  <h2>Accounts</h2>
  <table><thead><tr><th>Account</th><th>Plan</th><th>ARR</th><th>Health</th>
  <th>Risk</th><th>Renewal</th><th>Likelihood</th><th>ARR at risk</th></tr></thead>
  <tbody id="accounts"></tbody></table>
</div>
<div class="section">
  <h2>At-risk accounts</h2>
  <table><thead><tr><th>Account</th><th>Tier</th><th>Top driver</th></tr></thead>
  <tbody id="atrisk"></tbody></table>
</div>
<div class="section">
  <h2>Open alerts</h2>
  <table><thead><tr><th>Rule</th><th>Account</th><th>Message</th><th>Delivery</th></tr></thead>
  <tbody id="alerts"></tbody></table>
  <button onclick="digest()">Flush digest</button>
</div>
<div class="section">
  <h2>Actions</h2>
  <button onclick="refreshAll()">Refresh scores &amp; alerts</button>
  <span style="margin-left: 8px; color: #5b6470; font-size: 13px;">
    Save plays are approved from the CLI (<code>plays approve &lt;id&gt;</code>) — never auto-executed.
  </span>
</div>
<div class="section"><h2>Activity</h2><div id="log">Loading…</div></div>
<script>
async function j(u, o) { const r = await fetch(u, o); return r.json(); }
function pill(t) { return '<span class="pill ' + t + '">' + t + '</span>'; }
async function load() {
  const p = await j('/api/portfolio');
  document.getElementById('stats').innerHTML =
    '<div class="card"><div class="label">Accounts</div><div class="value">' + p.accounts + '</div></div>' +
    '<div class="card"><div class="label">Total ARR</div><div class="value">$' + p.total_arr.toLocaleString() + '</div></div>' +
    '<div class="card"><div class="label">ARR at risk</div><div class="value">$' + p.total_arr_at_risk.toLocaleString() + '</div></div>' +
    '<div class="card"><div class="label">Weighted renewal likelihood</div><div class="value">' + (p.weighted_renewal_likelihood * 100).toFixed(1) + '%</div></div>';
  const accts = await j('/api/accounts');
  document.getElementById('accounts').innerHTML = accts.map(a =>
    '<tr><td>' + a.name + '</td><td>' + a.plan_tier + '</td><td>$' + a.arr.toLocaleString() + '</td>' +
    '<td>' + (a.health === null ? 'insufficient data' : a.health.toFixed(1)) + '</td>' +
    '<td>' + pill(a.risk_tier) + '</td><td>' + a.renewal_date + ' (' + a.days_to_renewal + 'd)</td>' +
    '<td>' + (a.likelihood * 100).toFixed(0) + '%</td><td>$' + a.arr_at_risk.toLocaleString() + '</td></tr>').join('');
  const risk = await j('/api/at-risk');
  document.getElementById('atrisk').innerHTML = risk.length ? risk.map(r =>
    '<tr><td>' + r.account_name + '</td><td>' + pill(r.tier) + '</td><td>' +
    (r.top_contributor || '—') + '</td></tr>').join('') :
    '<tr><td colspan="3">No accounts at high or critical risk.</td></tr>';
  const alerts = await j('/api/alerts?status=fired');
  document.getElementById('alerts').innerHTML = alerts.length ? alerts.map(a =>
    '<tr><td>' + a.rule + '</td><td>' + a.account_id + '</td><td>' + a.message + '</td><td>' + a.delivery + '</td></tr>').join('') :
    '<tr><td colspan="4">No fired alerts.</td></tr>';
  const audit = await j('/api/audit?limit=10');
  document.getElementById('log').textContent = audit.length ?
    audit.map(e => e.timestamp + '  ' + e.actor + '  ' + e.action + '  ' + e.entity_id + '  ' + e.detail).join('\\n') :
    'No audit entries yet.';
}
async function refreshAll() { await j('/api/refresh', {method: 'POST'}); load(); }
async function digest() { await j('/api/digest', {method: 'POST'}); load(); }
load();
</script>
</body>
</html>
"""


def render_console() -> str:
    return CONSOLE_HTML
