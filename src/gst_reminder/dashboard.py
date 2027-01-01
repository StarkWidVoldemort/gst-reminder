"""Local dashboard. Listens on this computer only."""

import calendar
import os
import re
import secrets
import webbrowser
from datetime import date, datetime
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit

from .agent import manual_block, send_now
from .calendar_rules import latest_cycle, month_period
from .config import IST, Settings, now_ist
from .db import Database
from .whatsapp import send_template

TOKEN = secrets.token_urlsafe(16)  # stops other websites submitting the forms

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>GST reminders</title>
<style>body{{font-family:system-ui,sans-serif;margin:24px}}table{{border-collapse:collapse;width:100%}}
td,th{{border-bottom:1px solid #ddd;padding:8px;text-align:left}}.wrap{{overflow-x:auto}}
input,select,button{{font:inherit;padding:6px}}input[type=checkbox]{{width:20px;height:20px}}
.error{{color:#b3261e;font-weight:bold}}.note{{font-weight:bold}}fieldset{{margin:16px 0}}
th[data-sort]{{cursor:pointer;text-decoration:underline}}</style>
<h1>GST reminders</h1>{error}
<form method="get">Bills month:
<select name="m" onchange="this.form.submit()">{months}</select>
<select name="y" onchange="this.form.submit()">{years}</select></form>
<p>{summary}</p>
{note}{send_all}
<fieldset><legend>{title}</legend>{client_form}</fieldset>
<p>Click an underlined heading to sort.</p>
<div class="wrap"><table id="t"><thead><tr><th data-sort>Bills received</th><th data-sort>Code</th>
<th data-sort>Company</th><th data-sort>Client</th><th>Phone</th><th data-sort>Filing</th>
<th data-sort>Reminder</th><th>Agent's last decision</th><th></th></tr></thead><tbody>{rows}</tbody></table></div>
<script>
const body = document.querySelector("#t tbody");
const heads = [...document.querySelectorAll("#t th")];
const key = (row, i) => row.cells[i].dataset.key ?? row.cells[i].textContent;
function sortBy(i, dir) {{
  [...body.rows].sort((a, b) => dir * key(a, i).localeCompare(key(b, i), undefined, {{numeric: true}}))
    .forEach(row => body.appendChild(row));
}}
let saved = null;
try {{ saved = JSON.parse(localStorage.getItem("sort")); }} catch (e) {{}}
if (saved) sortBy(saved.i, saved.dir);
heads.forEach((th, i) => {{
  if (!th.hasAttribute("data-sort")) return;
  th.onclick = () => {{
    saved = {{i: i, dir: saved && saved.i === i ? -saved.dir : 1}};
    sortBy(saved.i, saved.dir);
    try {{ localStorage.setItem("sort", JSON.stringify(saved)); }} catch (e) {{}}
  }};
}});
</script></html>"""


def latest_month(today: date) -> str:
    return latest_cycle(today, "monthly").period


def valid_month(value: str, today: date) -> str:
    latest = latest_month(today)
    ok = re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", value or "")
    return value if ok else latest


def client_form(hidden: str, client=None) -> str:
    """The add form, or the edit form when a client is given."""
    value = {k: escape(client[k]) if client else "" for k in ("code", "name", "contact", "phone")}
    quarterly = " selected" if client and client["filing"] == "quarterly" else ""
    return (
        f"<form method='post' action='{'/edit' if client else '/add'}'>{hidden}"
        f"<input name='code' placeholder='Code e.g. C004' value='{value['code']}' required"
        "> "
        f"<input type='hidden' name='old_code' value='{value['code']}'>"
        f"<input name='name' placeholder='Company name' value='{value['name']}' required> "
        f"<input name='contact' placeholder=\"Client's name\" value='{value['contact']}' required> "
        f"<input name='phone' placeholder='10 digit mobile' value='{value['phone']}' required> "
        f"<select name='filing'><option value='monthly'>Monthly</option>"
        f"<option value='quarterly'{quarterly}>Quarterly</option></select> "
        f"<button>{'Save changes' if client else 'Add client'}</button>"
        f"{' <a href=/>Cancel</a>' if client else ''}</form>")


def render(db: Database, settings: Settings, today: date, month: str, error: str = "",
           edit: str = "", note: str = "") -> str:
    month = valid_month(month, today)
    hidden = (f"<input type='hidden' name='token' value='{TOKEN}'>"
              f"<input type='hidden' name='month' value='{month}'>")
    rows, pending, received, ready = [], 0, 0, 0
    real = "" if settings.dry_run else "REAL "
    if month > latest_month(today) and not error:
        error = "This month has not ended yet, so no reminders are due for it."
    months = "".join(
        f"<option value='{n:02d}'{' selected' if n == int(month[5:]) else ''}>{calendar.month_name[n]}</option>"
        for n in range(1, 13))
    years = "".join(
        f"<option{' selected' if y == int(month[:4]) else ''}>{y}</option>"
        for y in range(2025, max(today.year + 1, int(month[:4])) + 1))
    for c in db.clients():
        code = escape(c["code"])
        period = month_period(month, c["filing"])
        send = ""
        if manual_block(db, settings, c, month, today) is None:
            ready += 1
            send = (f"<form method='post' action='/send' onsubmit=\"return confirm("
                    f"'Send a {real}WhatsApp reminder to this client?')\">{hidden}"
                    f"<input type='hidden' name='code' value='{code}'><button>Send now</button></form>")
        if period is None:
            box, message, why, state = "Due at quarter end", "-", "-", "2"
        else:
            done = db.is_submitted(c["code"], period)
            received += done
            pending += not done
            state = "1" if done else "0"
            box = (f"<form method='post' action='/received'>{hidden}"
                   f"<input type='hidden' name='code' value='{code}'>"
                   f"<input type='checkbox' name='done' value='1' aria-label='Bills received'"
                   f"{' checked' if done else ''} onchange='this.form.submit()'></form>")
            history = db.history(c["code"], period, live=not settings.dry_run)
            message = f"{history[-1]['status']} on {date.fromisoformat(history[-1]['sent_on']):%d %b %Y}" if history else "Not sent"
            d = db.last_decision(c["code"], period)
            why = f"{d['action']} ({d['source']}): {d['reason']}" if d else "-"
        delete = (f"<form method='post' action='/delete' onsubmit=\"return confirm("
                  f"'Delete this client and their history?')\">{hidden}"
                  f"<input type='hidden' name='code' value='{code}'><button>Delete</button></form>")
        opt = "" if c["opt_in"] else " (reminders off)"
        edit_link = f"<a href='/?month={month}&edit={quote(c['code'])}'>Edit</a>"
        rows.append(f"<tr><td data-key='{state}'>{box}</td><td>{code}</td><td>{escape(c['name'])}</td>"
                    f"<td>{escape(c['contact'] or '-')}</td>"
                    f"<td>{escape(c['phone'])}{opt}</td><td>{c['filing']}</td>"
                    f"<td>{escape(message)}</td><td>{escape(why)}</td><td>{send} {edit_link} {delete}</td></tr>")
    editing = next((c for c in db.clients() if c["code"] == edit), None)
    mode = "DRY RUN (nothing is really sent)" if settings.dry_run else "LIVE"
    send_all = (f"<form method='post' action='/send-all' onsubmit=\"return confirm("
                f"'Send {real}WhatsApp reminders to {ready} client(s)?')\">{hidden}"
                f"<button>Send to all pending ({ready})</button></form>") if ready else ""
    return PAGE.format(
        note=f"<p class='note'>{escape(note)}</p>" if note else "", send_all=send_all,
        error=f"<p class='error'>{escape(error)}</p>" if error else "", months=months,
        years=years, title="Edit client" if editing else "Add a client",
        client_form=client_form(hidden, editing), rows="".join(rows),
        summary=f"{pending} pending, {received} received. Mode: {mode}")


def handle_post(db: Database, path: str, form: dict, today: date) -> str:
    """Apply one form. Returns an error message, or "" on success."""
    code = form.get("code", "").strip()
    if path == "/add":
        try:
            # Only add clients who have agreed to WhatsApp messages.
            db.add_client({**form, "opt_in": "yes"})
        except ValueError as e:
            return f"Not added: {e}"
        return ""
    old_code = form.get("old_code", "").strip() if path == "/edit" else ""
    client = next((c for c in db.clients() if c["code"] == (old_code or code)), None)
    if client is None:
        return "Client not found"
    if path == "/edit":
        try:
            db.update_client({**form, "opt_in": "yes"}, old_code or None)
        except ValueError as e:
            return f"Not saved: {e}"
    elif path == "/delete":
        db.delete_client(code)
    elif path == "/received":
        period = month_period(valid_month(form.get("month", ""), today), client["filing"])
        if period:
            db.set_submitted(code, period, today.isoformat() if form.get("done") else None)
    return ""


def handle_send(db: Database, settings: Settings, path: str, form: dict, now: datetime,
                send=send_template) -> str:
    """The "Send now" and "Send to all pending" buttons. Returns a line to show."""
    month = valid_month(form.get("month", ""), now.date())
    clients = db.clients()
    if path == "/send":
        clients = [c for c in clients if c["code"] == form.get("code", "").strip()]
        if not clients:
            return "Client not found"
    else:
        clients = [c for c in clients if manual_block(db, settings, c, month, now.date()) is None]
    results = [(c["code"], *send_now(db, settings, c, month, now, send)) for c in clients]
    count = {s: sum(r[1] == s for r in results) for s in ("sent", "dry_run", "failed", "skipped")}
    text = (f"Sent: {count['sent']}, dry run: {count['dry_run']}, failed: {count['failed']}, "
            f"skipped: {count['skipped']}.")
    problems = [f"{code}: {detail}" for code, status, detail in results
                if status in ("failed", "skipped")]
    return f"{text} {problems[0][:200]}" if problems else text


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
            day = today or now_ist().date()
            month = query.get("month", [""])[0]
            error = query.get("error", [""])[0]
            if "m" in query and "y" in query:  # from the two dropdowns
                month = f"{query['y'][0]}-{query['m'][0]}"
            body = render(db, settings, day, month, error, query.get("edit", [""])[0],
                          query.get("note", [""])[0]).encode()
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
            error = note = ""
            if self.path in ("/send", "/send-all"):
                now = datetime(day.year, day.month, day.day, 11, tzinfo=IST) if today else now_ist()
                note = handle_send(db, settings, self.path, form, now)
            else:
                error = handle_post(db, self.path, form, day)
            self.send_response(303)
            self.send_header("Location",
                             f"/?month={valid_month(form.get('month', ''), day)}&error={quote(error)}"
                             f"&note={quote(note)}")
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
