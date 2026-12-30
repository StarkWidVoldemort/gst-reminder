"""Local dashboard. Listens on this computer only."""

import os
import re
import secrets
import webbrowser
from datetime import date
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit

from .calendar_rules import latest_cycle, month_period
from .config import Settings, now_ist
from .db import Database

TOKEN = secrets.token_urlsafe(16)  # stops other websites submitting the forms

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>GST reminders</title>
<style>body{{font-family:system-ui,sans-serif;margin:24px}}table{{border-collapse:collapse;width:100%}}
td,th{{border-bottom:1px solid #ddd;padding:8px;text-align:left}}.wrap{{overflow-x:auto}}
input,select,button{{font:inherit;padding:6px}}input[type=checkbox]{{width:20px;height:20px}}
.error{{color:#b3261e;font-weight:bold}}fieldset{{margin:16px 0}}</style>
<h1>GST reminders</h1>{error}
<form method="get">Bills month: <input type="month" name="month" value="{month}" max="{latest}"
 onchange="this.form.submit()"> <button>Show</button></form>
<p>{summary}</p>
<fieldset><legend>Add a client</legend><form method="post" action="/add">{hidden}
<input name="code" placeholder="Code e.g. C004" required>
<input name="name" placeholder="Business name" required>
<input name="phone" placeholder="10 digit mobile" required>
<select name="filing"><option value="monthly">Monthly</option><option value="quarterly">Quarterly</option></select>
<label><input type="checkbox" name="opt_in" value="yes"> Agreed to WhatsApp messages</label>
<button>Add client</button></form></fieldset>
<div class="wrap"><table><tr><th>Bills received</th><th>Code</th><th>Client</th><th>Phone</th>
<th>Filing</th><th>Reminder</th><th>Agent's last decision</th><th></th></tr>{rows}</table></div></html>"""


def latest_month(today: date) -> str:
    return latest_cycle(today, "monthly").period


def valid_month(value: str, today: date) -> str:
    latest = latest_month(today)
    ok = re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", value or "") and value <= latest
    return value if ok else latest


def render(db: Database, settings: Settings, today: date, month: str, error: str = "") -> str:
    month = valid_month(month, today)
    hidden = (f"<input type='hidden' name='token' value='{TOKEN}'>"
              f"<input type='hidden' name='month' value='{month}'>")
    rows, pending, received = [], 0, 0
    for c in db.clients():
        code = escape(c["code"])
        period = month_period(month, c["filing"])
        if period is None:
            box, message, why = "Due at quarter end", "-", "-"
        else:
            done = db.is_submitted(c["code"], period)
            received += done
            pending += not done
            box = (f"<form method='post' action='/received'>{hidden}"
                   f"<input type='hidden' name='code' value='{code}'>"
                   f"<input type='checkbox' name='done' value='1' aria-label='Bills received'"
                   f"{' checked' if done else ''} onchange='this.form.submit()'></form>")
            history = db.history(c["code"], period, live=not settings.dry_run)
            message = f"{history[-1]['status']} on {history[-1]['sent_on']}" if history else "Not sent"
            d = db.last_decision(c["code"], period)
            why = f"{d['action']} ({d['source']}): {d['reason']}" if d else "-"
        delete = (f"<form method='post' action='/delete' onsubmit=\"return confirm("
                  f"'Delete this client and their history?')\">{hidden}"
                  f"<input type='hidden' name='code' value='{code}'><button>Delete</button></form>")
        opt = "" if c["opt_in"] else " (no messages)"
        rows.append(f"<tr><td>{box}</td><td>{code}</td><td>{escape(c['name'])}</td>"
                    f"<td>{escape(c['phone'])}{opt}</td><td>{c['filing']}</td>"
                    f"<td>{escape(message)}</td><td>{escape(why)}</td><td>{delete}</td></tr>")
    mode = "DRY RUN (nothing is really sent)" if settings.dry_run else "LIVE"
    return PAGE.format(
        error=f"<p class='error'>{escape(error)}</p>" if error else "", month=month,
        latest=latest_month(today), hidden=hidden, rows="".join(rows),
        summary=f"{pending} pending, {received} received. Mode: {mode}")


def handle_post(db: Database, path: str, form: dict, today: date) -> str:
    """Apply one form. Returns an error message, or "" on success."""
    code = form.get("code", "").strip()
    if path == "/add":
        try:
            db.add_client({**form, "opt_in": form.get("opt_in", "no")})
        except ValueError as e:
            return f"Not added: {e}"
        return ""
    client = next((c for c in db.clients() if c["code"] == code), None)
    if client is None:
        return "Client not found"
    if path == "/delete":
        db.delete_client(code)
    elif path == "/received":
        period = month_period(valid_month(form.get("month", ""), today), client["filing"])
        if period:
            db.set_submitted(code, period, today.isoformat() if form.get("done") else None)
    return ""


class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"  # Windows would allow two copies on one port


def serve(db: Database, settings: Settings, port: int = 8000, today: date | None = None) -> None:
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    url = f"http://127.0.0.1:{port}"

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.headers.get("Host") not in allowed_hosts:
                return self.send_error(403)
            parts = urlsplit(self.path)
            if parts.path != "/":
                return self.send_error(404)
            query = parse_qs(parts.query)
            body = render(db, settings, today or now_ist().date(),
                          query.get("month", [""])[0], query.get("error", [""])[0]).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            if self.headers.get("Host") not in allowed_hosts or length > 2000:
                return self.send_error(403)
            form = {k: v[0] for k, v in parse_qs(self.rfile.read(length).decode()).items()}
            if form.get("token") != TOKEN:
                return self.send_error(403, "Reload the page and try again")
            day = today or now_ist().date()
            error = handle_post(db, self.path, form, day)
            self.send_response(303)
            self.send_header("Location",
                             f"/?month={valid_month(form.get('month', ''), day)}&error={quote(error)}")
            self.end_headers()

    try:
        server = Server(("127.0.0.1", port), Handler)
    except OSError:
        print(f"Port {port} is busy. The dashboard is probably already open: {url}")
        webbrowser.open(url)
        return
    print(f"Dashboard: {url}  (keep this window open; Ctrl+C to stop)")
    webbrowser.open(url)
    with server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
