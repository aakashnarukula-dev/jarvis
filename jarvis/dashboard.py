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
  header a { color: var(--accent); text-decoration: none; }
  header a:hover { text-decoration: underline; }
</style>
</head>
<body>
<header>
  <h1>Jarvis</h1>
  <span class="stat">cheap <b id="cheap">-</b></span>
  <span class="stat">strong <b id="strong">-</b></span>
  <span class="stat">auto-approve <b id="auto">-</b></span>
  <span class="stat">workspace <b id="workspace">-</b></span>
  <a href="/contacts">Contacts</a>
  <a href="/secrets">Secrets</a>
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


_CONTACTS_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Jarvis Contacts</title>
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
  a { color: var(--accent); text-decoration: none; }
  a:hover { text-decoration: underline; }
  main { padding: 22px; display: grid; gap: 28px; max-width: 760px; }
  h2 {
    font-size: 12px;
    letter-spacing: 1px;
    text-transform: uppercase;
    color: var(--accent);
    margin: 0 0 12px;
  }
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
  tr:hover td { background: var(--panel); }
  input {
    background: var(--bg);
    border: 1px solid var(--border);
    color: var(--fg);
    font-family: inherit;
    font-size: 13px;
    padding: 7px 10px;
    border-radius: 4px;
  }
  button {
    background: var(--panel);
    border: 1px solid var(--border);
    color: var(--accent);
    font-family: inherit;
    font-size: 12px;
    padding: 6px 12px;
    border-radius: 4px;
    cursor: pointer;
  }
  button:hover { border-color: var(--accent); }
  form { display: flex; gap: 10px; flex-wrap: wrap; }
  .empty { color: var(--muted); padding: 14px 12px; }
</style>
</head>
<body>
<header>
  <h1>Jarvis Contacts</h1>
  <a href="/">&larr; Dashboard</a>
</header>
<main>
  <section>
    <h2>WhatsApp Allowlist</h2>
    <table>
      <thead><tr><th>Name</th><th>Phone</th><th></th></tr></thead>
      <tbody id="allow"><tr><td colspan="3" class="empty">loading...</td></tr></tbody>
    </table>
  </section>

  <section>
    <h2>Add Contact</h2>
    <form id="addForm">
      <input id="addName" placeholder="name" required>
      <input id="addPhone" placeholder="phone (optional)">
      <button type="submit">Add</button>
    </form>
  </section>

  <section>
    <h2>Import from Google Contacts</h2>
    <table>
      <thead><tr><th>Name</th><th>Phone</th><th>Email</th><th></th></tr></thead>
      <tbody id="google"><tr><td colspan="4" class="empty">loading...</td></tr></tbody>
    </table>
  </section>
</main>
<script>
function esc(v) {
  return String(v == null ? "" : v)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
function renderAllow(allow) {
  const body = document.getElementById("allow");
  if (!allow.length) {
    body.innerHTML = '<tr><td colspan="3" class="empty">no contacts allowed yet</td></tr>';
    return;
  }
  body.innerHTML = allow.map(c =>
    "<tr><td>" + esc(c.name) + "</td><td>" + esc(c.phone || "") + "</td>"
    + '<td><button data-name="' + esc(c.name) + '">Remove</button></td></tr>'
  ).join("");
  body.querySelectorAll("button").forEach(b =>
    b.onclick = () => post("/api/contacts/remove", {name: b.dataset.name}));
}
function renderGoogle(google) {
  const body = document.getElementById("google");
  if (!google.length) {
    body.innerHTML = '<tr><td colspan="4" class="empty">Google contacts not configured</td></tr>';
    return;
  }
  body.innerHTML = google.map(c =>
    "<tr><td>" + esc(c.name) + "</td><td>" + esc(c.phone || "") + "</td>"
    + "<td>" + esc(c.email || "") + "</td>"
    + '<td><button data-name="' + esc(c.name) + '" data-phone="' + esc(c.phone || "") + '">Add</button></td></tr>'
  ).join("");
  body.querySelectorAll("button").forEach(b =>
    b.onclick = () => post("/api/contacts/add", {name: b.dataset.name, phone: b.dataset.phone || null}));
}
async function load() {
  const data = await fetch("/api/contacts").then(r => r.json());
  renderAllow(data.allow || []);
  renderGoogle(data.google || []);
}
async function post(url, payload) {
  const data = await fetch(url, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(payload),
  }).then(r => r.json());
  if (data.allow) renderAllow(data.allow);
}
document.getElementById("addForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = document.getElementById("addName").value.trim();
  const phone = document.getElementById("addPhone").value.trim();
  if (!name) return;
  await post("/api/contacts/add", {name: name, phone: phone || null});
  e.target.reset();
});
load();
</script>
</body>
</html>"""


_SECRETS_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Jarvis Secrets</title>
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
  a { color: var(--accent); text-decoration: none; }
  a:hover { text-decoration: underline; }
  main { padding: 22px; display: grid; gap: 28px; max-width: 760px; }
  h2 {
    font-size: 12px;
    letter-spacing: 1px;
    text-transform: uppercase;
    color: var(--accent);
    margin: 0 0 12px;
  }
  .note { color: var(--muted); line-height: 1.6; margin: 0 0 4px; }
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
  tr:hover td { background: var(--panel); }
  input {
    background: var(--bg);
    border: 1px solid var(--border);
    color: var(--fg);
    font-family: inherit;
    font-size: 13px;
    padding: 7px 10px;
    border-radius: 4px;
  }
  button {
    background: var(--panel);
    border: 1px solid var(--border);
    color: var(--accent);
    font-family: inherit;
    font-size: 12px;
    padding: 6px 12px;
    border-radius: 4px;
    cursor: pointer;
  }
  button:hover { border-color: var(--accent); }
  form { display: flex; gap: 10px; flex-wrap: wrap; }
  .empty { color: var(--muted); padding: 14px 12px; }
</style>
</head>
<body>
<header>
  <h1>Jarvis Secrets</h1>
  <a href="/">&larr; Dashboard</a>
</header>
<main>
  <section>
    <p class="note">Credentials are stored in the macOS Keychain. Values are write-only:
      they can be set or removed here but are never shown or returned by the dashboard.</p>
  </section>

  <section>
    <h2>Add Credential</h2>
    <form id="addForm">
      <input id="addName" placeholder="ANTHROPIC_API_KEY, TELEGRAM_BOT_TOKEN, ..." required>
      <input id="addValue" type="password" placeholder="value (write-only)" required>
      <button type="submit">Save</button>
    </form>
  </section>

  <section>
    <h2>Stored Credentials</h2>
    <table>
      <thead><tr><th>Name</th><th></th></tr></thead>
      <tbody id="names"><tr><td colspan="2" class="empty">loading...</td></tr></tbody>
    </table>
  </section>
</main>
<script>
function esc(v) {
  return String(v == null ? "" : v)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
function render(names) {
  const body = document.getElementById("names");
  if (!names.length) {
    body.innerHTML = '<tr><td colspan="2" class="empty">no credentials stored yet</td></tr>';
    return;
  }
  body.innerHTML = names.map(n =>
    "<tr><td>" + esc(n) + "</td>"
    + '<td><button data-name="' + esc(n) + '">Remove</button></td></tr>'
  ).join("");
  body.querySelectorAll("button").forEach(b =>
    b.onclick = () => post("/api/secrets/remove", {name: b.dataset.name}));
}
async function load() {
  const data = await fetch("/api/secrets").then(r => r.json());
  render(data.names || []);
}
async function post(url, payload) {
  const data = await fetch(url, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(payload),
  }).then(r => r.json());
  if (data.names) render(data.names);
}
document.getElementById("addForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = document.getElementById("addName").value.trim();
  const value = document.getElementById("addValue").value;
  if (!name || !value) return;
  await post("/api/secrets/set", {name: name, value: value});
  e.target.reset();
});
load();
setInterval(load, 5000);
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

    @app.get("/contacts", response_class=HTMLResponse)
    def contacts_page() -> str:
        return _CONTACTS_PAGE

    @app.get("/api/contacts")
    def contacts_list() -> dict:
        from jarvis.contacts import ContactStore, google_contacts

        try:
            google = google_contacts()
        except Exception:
            google = []
        return {"allow": ContactStore().allowed(), "google": google}

    @app.post("/api/contacts/add")
    def contacts_add(body: dict) -> dict:
        from jarvis.contacts import ContactStore

        store = ContactStore()
        store.add(body["name"], body.get("phone"))
        return {"ok": True, "allow": store.allowed()}

    @app.post("/api/contacts/remove")
    def contacts_remove(body: dict) -> dict:
        from jarvis.contacts import ContactStore

        store = ContactStore()
        store.remove(body["name"])
        return {"ok": True, "allow": store.allowed()}

    @app.get("/secrets", response_class=HTMLResponse)
    def secrets_page() -> str:
        return _SECRETS_PAGE

    @app.get("/api/secrets")
    def secrets_list() -> dict:
        from jarvis.secrets import SecretStore

        return {"names": SecretStore().list_names()}

    @app.post("/api/secrets/set")
    def secrets_set(body: dict) -> dict:
        from jarvis.secrets import SecretStore

        store = SecretStore()
        store.set(body["name"], body["value"])
        return {"ok": True, "names": store.list_names()}

    @app.post("/api/secrets/remove")
    def secrets_remove(body: dict) -> dict:
        from jarvis.secrets import SecretStore

        store = SecretStore()
        store.delete(body["name"])
        return {"ok": True, "names": store.list_names()}

    return app


def run(config: Config | None = None, host: str = "127.0.0.1",
        port: int = 8787) -> None:
    import uvicorn
    uvicorn.run(create_app(config or Config()), host=host, port=port)
