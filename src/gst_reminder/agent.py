"""The agent: hard rules first, then the LLM, then a safety net."""

from datetime import date, datetime

from .calendar_rules import Cycle, current_cycle, month_period
from .config import Settings
from .db import Database
from .llm import ask_llm
from .whatsapp import send_template

MAX_REMINDERS = 4  # per client per period
MIN_GAP_DAYS = 3  # relaxed to 1 in the last 3 days
MUST_SEND_DAYS = 3  # the model cannot "wait" this close to the due date
OFFICE_HOURS = range(10, 19)  # 10:00 to 18:59 IST


def fallback(days_left: int) -> dict:
    """Used when no model answers."""
    urgent = days_left <= MUST_SEND_DAYS
    action = "send" if days_left <= 7 else "wait"
    return {"action": action, "tone": "urgent" if urgent else "gentle", "reason": "fixed schedule"}


def blocked_reason(client, cycle: Cycle, history: list, submitted: bool, today: date) -> str | None:
    """Rules the model is never allowed to override."""
    if not client["opt_in"]:
        return "no opt-in"
    if submitted:
        return "bills received"
    if any(m["sent_on"] == today.isoformat() for m in history):
        return "already tried today"
    delivered = [m for m in history if m["status"] in ("sent", "dry_run")]
    if len(delivered) >= MAX_REMINDERS:
        return "reminder limit reached - call the client"
    if delivered:
        gap = (today - date.fromisoformat(delivered[-1]["sent_on"])).days
        if gap < (1 if cycle.days_left <= MUST_SEND_DAYS else MIN_GAP_DAYS):
            return "reminded recently"
    return None


def decide(facts: dict, settings: Settings, ask=ask_llm) -> tuple[dict, str]:
    try:
        decision, source = ask(facts, settings), "llm"
    except Exception as e:  # any model or network problem must not stop reminders
        print(f"  model unavailable ({e.__class__.__name__}), using fixed schedule")
        decision, source = fallback(facts["days_left"]), "fallback"
    if facts["days_left"] <= MUST_SEND_DAYS and decision["action"] == "wait":
        decision = {"action": "send", "tone": "urgent", "reason": "deadline is near"}
        source = "safety-net"
    return decision, source


def deliver(db: Database, settings: Settings, client, cycle: Cycle, tone: str, today: date,
            send) -> tuple[str, str]:
    """Send one reminder (or pretend to, in dry run) and record the result."""
    code, live = client["code"], not settings.dry_run
    if not db.claim(code, cycle.period, today.isoformat(), live, tone):
        return "skipped", "already tried today"
    template = settings.template_urgent if tone == "urgent" else settings.template_gentle
    # "name" is the company; the company goes with the month so each message is specific.
    params = [client["contact"] or client["name"], f"{client['name']} ({cycle.label})", cycle.target,
              f"{cycle.due:%d %b %Y}", settings.firm_name]
    try:
        if live:
            status, detail = "sent", send(client["phone"], template, params, settings)
        else:
            status, detail = "dry_run", f"{template} {params}"
    except RuntimeError as e:
        status, detail = "failed", str(e)
    db.finish(code, cycle.period, today.isoformat(), live, status, detail)
    return status, detail


def manual_block(db: Database, settings: Settings, client, month: str, today: date) -> str | None:
    """Why the "Send now" button cannot be used for this client, or None if it can."""
    cycle = current_cycle(today, client["filing"])
    if cycle is None or month_period(month, client["filing"]) != cycle.period:
        return "no reminder is open for this month"
    if not client["opt_in"]:
        return "reminders are off"
    if db.is_submitted(client["code"], cycle.period):
        return "bills received"
    history = db.history(client["code"], cycle.period, not settings.dry_run)
    if any(m["sent_on"] == today.isoformat() and m["status"] != "failed" for m in history):
        return "already sent today"
    return None


def send_now(db: Database, settings: Settings, client, month: str, now: datetime,
             send=send_template) -> tuple[str, str]:
    """A send you asked for: no model and no gap rule, but no accidental repeats."""
    today, live = now.date(), not settings.dry_run
    if live and now.hour not in OFFICE_HOURS:
        return "skipped", "messages go only between 10:00 and 19:00"
    blocked = manual_block(db, settings, client, month, today)
    if blocked:
        return "skipped", blocked
    cycle = current_cycle(today, client["filing"])
    db.forget_failed(client["code"], cycle.period, today.isoformat(), live)  # allow a retry
    tone = "urgent" if cycle.days_left <= MUST_SEND_DAYS else "gentle"
    return deliver(db, settings, client, cycle, tone, today, send)


def run(db: Database, settings: Settings, now: datetime, ask=ask_llm, send=send_template) -> dict:
    counts = {"sent": 0, "dry_run": 0, "failed": 0, "skipped": 0}
    today, live = now.date(), not settings.dry_run
    if live and now.hour not in OFFICE_HOURS:
        print("Outside office hours (10:00-19:00 IST); nothing sent.")
        return counts

    for client in db.clients():
        code = client["code"]
        cycle = current_cycle(today, client["filing"])
        if cycle is None:
            counts["skipped"] += 1
            continue
        history = db.history(code, cycle.period, live)
        blocked = blocked_reason(client, cycle, history, db.is_submitted(code, cycle.period), today)
        if blocked:
            print(f"{code}: skip - {blocked}")
            counts["skipped"] += 1
            continue

        delivered = [m for m in history if m["status"] in ("sent", "dry_run")]
        facts = {
            "return": cycle.target,
            "days_left": cycle.days_left,
            "reminders_already_sent": len(delivered),
            "days_since_last": (today - date.fromisoformat(delivered[-1]["sent_on"])).days
            if delivered else None,
        }
        decision, source = decide(facts, settings, ask)
        db.log_decision(code, cycle.period, now.isoformat(timespec="seconds"),
                        decision["action"], decision["tone"], source, decision["reason"])
        if decision["action"] == "wait":
            print(f"{code}: wait ({source}: {decision['reason']})")
            counts["skipped"] += 1
            continue

        status, detail = deliver(db, settings, client, cycle, decision["tone"], today, send)
        if status == "skipped":
            counts["skipped"] += 1
            continue
        print(f"{code}: {status} ({decision['tone']}, {source}){' - ' + detail if status == 'failed' else ''}")
        counts[status] += 1
    return counts
