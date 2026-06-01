from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING

from jarvis.config import Config
from jarvis.cost import CostMeter

if TYPE_CHECKING:
    from fastapi import FastAPI

_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Jarvis Glass Cockpit</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600&display=swap" rel="stylesheet">
<style>
  :root {
    --bg: #0a0e14;
    --panel: #111722;
    --border: #1d2735;
    --fg: #c5d1e0;
    --muted: #5b6b80;
    --accent: #22d3ee;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--fg);
    font-family: "JetBrains Mono", "SF Mono", Menlo, Consolas, monospace;
    font-size: 13px;
  }
  header {
    padding: 16px 22px;
    border-bottom: 1px solid var(--border);
    background: var(--panel);
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 18px;
  }
  header h1 {
    margin: 0;
    font-size: 16px;
    letter-spacing: 2px;
    color: var(--accent);
    text-transform: uppercase;
  }
  .stat { color: var(--muted); }
  .stat b { color: var(--fg); font-weight: 600; }
  main { padding: 22px; }
  table { width: 100%; border-collapse: collapse; }
  th, td {
    text-align: left;
    padding: 7px 12px;
    border-bottom: 1px solid var(--border);
    white-space: nowrap;
  }
  th {
    color: var(--accent);
    text-transform: uppercase;
    font-size: 11px;
    letter-spacing: 1px;
  }
  td.wrap { white-space: normal; color: var(--muted); }
  tr:hover td { background: var(--panel); }
  .pill {
    display: inline-block;
    padding: 1px 8px;
    border-radius: 10px;
    border: 1px solid var(--border);
    font-size: 11px;
  }
  .empty { color: var(--muted); padding: 22px 12px; }
</style>
</head>
<body>
<header>
  <h1>Jarvis</h1>
  <span class="stat">cheap <b id="cheap">-</b></span>
  <span class="stat">strong <b id="strong">-</b></span>
  <span class="stat">auto-approve <b id="auto">-</b></span>
  <span class="stat">workspace <b id="workspace">-</b></span>
</header>
<main>
  <table>
    <thead>
      <tr><th>Time</th><th>Tool</th><th>Decision</th><th>Risk</th><th>Detail</th></tr>
    </thead>
    <tbody id="rows">
      <tr><td colspan="5" class="empty">loading...</td></tr>
    </tbody>
  </table>
</main>
<script>
function esc(v) {
  return String(v == null ? "" : v)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
async function refresh() {
  try {
    const [status, audit] = await Promise.all([
      fetch("/api/status").then(r => r.json()),
      fetch("/api/audit").then(r => r.json()),
    ]);
    document.getElementById("cheap").textContent = status.cheap_model;
    document.getElementById("strong").textContent = status.strong_model;
    document.getElementById("auto").textContent = status.auto_approve ? "on" : "off";
    document.getElementById("workspace").textContent = status.workspace;

    const rows = document.getElementById("rows");
    if (!audit.length) {
      rows.innerHTML = '<tr><td colspan="5" class="empty">no actions yet</td></tr>';
      return;
    }
    rows.innerHTML = audit.map(r => {
      const detail = r.args ? JSON.stringify(r.args) : (r.reason || "");
      return "<tr>"
        + "<td>" + esc(r.ts) + "</td>"
        + "<td>" + esc(r.tool) + "</td>"
        + '<td><span class="pill">' + esc(r.decision) + "</span></td>"
        + "<td>" + esc(r.risk) + "</td>"
        + '<td class="wrap">' + esc(detail) + "</td>"
        + "</tr>";
    }).join("");
  } catch (e) {
    /* keep last good render on transient errors */
  }
}
refresh();
setInterval(refresh, 2000);
</script>
</body>
</html>"""


def _read_audit(config: Config) -> list[dict]:
    """Parse the JSONL audit log into records, newest first; [] if missing."""
    path = config.audit_log
    if not path.exists():
        return []
    records: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    records.reverse()
    return records


def create_app(config: Config) -> "FastAPI":
    from fastapi import FastAPI
    from fastapi.responses import HTMLResponse

    app = FastAPI(title="Jarvis Dashboard")

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return _PAGE

    @app.get("/api/status")
    def status() -> dict:
        return {
            "cheap_model": config.cheap_model,
            "strong_model": config.strong_model,
            "auto_approve": config.auto_approve,
            "workspace": str(config.workspace),
            "audit_log": str(config.audit_log),
        }

    @app.get("/api/audit")
    def audit() -> list[dict]:
        return _read_audit(config)

    @app.get("/api/cost")
    def cost() -> dict:
        meter = CostMeter(os.environ.get("JARVIS_COST_FILE") or None)
        body = meter.total()
        body["note"] = "live totals from the router meter"
        return body

    return app


def run(config: Config | None = None, host: str = "127.0.0.1",
        port: int = 8787) -> None:
    import uvicorn
    uvicorn.run(create_app(config or Config()), host=host, port=port)
