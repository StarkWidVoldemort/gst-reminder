"""Command line entry point."""

import argparse
from datetime import datetime
from pathlib import Path

from .agent import run
from .config import IST, get_settings, now_ist
from .dashboard import serve
from .db import Database
from .llm import ask_llm
from .whatsapp import send_template


def main() -> None:
    parser = argparse.ArgumentParser(prog="gst-reminder")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("import", help="load clients from a CSV").add_argument("csv", type=Path)
    sub.add_parser("run", help="run the agent once").add_argument(
        "--date", help="pretend it is YYYY-MM-DD (dry run only)")
    board = sub.add_parser("dashboard", help="start the web dashboard")
    board.add_argument("--port", type=int, default=8000)
    board.add_argument("--date", help="pretend it is YYYY-MM-DD (dry run only)")
    sub.add_parser("test-send", help="send one real test message now").add_argument(
        "phone", help="your own number, e.g. 919812345678")
    sub.add_parser("test-llm", help="check that the model answers")
    args = parser.parse_args()

    settings = get_settings()
    db = Database(settings.db_path)
    if args.command == "import":
        try:
            print(f"Imported {db.import_csv(args.csv)} clients")
        except (ValueError, OSError) as e:
            raise SystemExit(f"Import failed: {e}")
    elif args.command == "test-send":
        params = ["Test Client", "Sample Traders (December 2026)", "GSTR-1", "11 Jan 2027", settings.firm_name]
        try:
            message_id = send_template(args.phone.lstrip("+"), settings.template_gentle,
                                       params, settings)
        except RuntimeError as e:
            raise SystemExit(f"Not sent. {e}")
        print(f"Accepted by WhatsApp. Check your phone. Message id: {message_id}")
    elif args.command == "test-llm":
        facts = {"return": "GSTR-1", "days_left": 6,
                 "reminders_already_sent": 0, "days_since_last": None}
        try:
            print(f"Model answered: {ask_llm(facts, settings)}")
        except Exception as e:
            raise SystemExit(f"No model answered. Last error: {e}")
    else:
        now = now_ist()
        if args.date:
            if not settings.dry_run:
                raise SystemExit("--date works only with DRY_RUN=true")
            now = datetime.fromisoformat(args.date).replace(hour=11, tzinfo=IST)
        if args.command == "run":
            print(run(db, settings, now))
        else:
            serve(db, settings, args.port, now.date() if args.date else None)
