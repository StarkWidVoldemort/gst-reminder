"""All SQL lives here."""

import csv
import re
import sqlite3
from contextlib import closing
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS clients (
    code TEXT PRIMARY KEY, name TEXT NOT NULL, phone TEXT NOT NULL,
    filing TEXT NOT NULL, opt_in INTEGER NOT NULL, contact TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS submissions (
    code TEXT, period TEXT, received_on TEXT, PRIMARY KEY (code, period));
CREATE TABLE IF NOT EXISTS messages (
    code TEXT, period TEXT, sent_on TEXT, live INTEGER, tone TEXT,
    status TEXT, detail TEXT,
    UNIQUE (code, period, sent_on, live));
CREATE TABLE IF NOT EXISTS decisions (
    code TEXT, period TEXT, at TEXT, action TEXT, tone TEXT,
    source TEXT, reason TEXT);
"""


COLUMNS = "clients (code, name, phone, filing, opt_in, contact) VALUES (?,?,?,?,?,?)"


def clean_client(row: dict) -> tuple:
    """Check one client and return it in table order."""
    try:
        code, name = row["code"].strip(), row["name"].strip()
        phone = re.sub(r"[\s+\-]", "", row["phone"])
        filing = row["filing"].strip().lower()
        opt_in = row["opt_in"].strip().lower()
    except (KeyError, AttributeError):
        raise ValueError("need code, name, phone, filing, opt_in") from None
    if not code or not name:
        raise ValueError("code and name are required")
    if re.fullmatch(r"\d{10}", phone):
        phone = "91" + phone
    if not re.fullmatch(r"91\d{10}", phone):
        raise ValueError("phone must be a 10 digit Indian mobile number")
    if filing not in ("monthly", "quarterly"):
        raise ValueError("filing must be monthly or quarterly")
    contact = (row.get("contact") or "").strip()
    return code, name, phone, filing, int(opt_in == "yes"), contact


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as con:
            con.executescript(SCHEMA)
            # Upgrade databases made before contact names existed.
            if "contact" not in [c["name"] for c in con.execute("PRAGMA table_info(clients)")]:
                con.execute("ALTER TABLE clients ADD COLUMN contact TEXT NOT NULL DEFAULT ''")

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        return con

    def _run(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with closing(self._connect()) as con, con:
            return con.execute(sql, args).fetchall()

    def import_csv(self, path: Path) -> int:
        """Add or update clients. Nothing is saved if any row is invalid."""
        rows = []
        with open(path, newline="", encoding="utf-8-sig") as f:
            for n, row in enumerate(csv.DictReader(f), start=2):
                try:
                    rows.append(clean_client(row))
                except ValueError as e:
                    raise ValueError(f"line {n}: {e}") from None
        with closing(self._connect()) as con, con:
            con.executemany(f"INSERT OR REPLACE INTO {COLUMNS}", rows)
        return len(rows)

    def add_client(self, row: dict) -> None:
        try:
            self._run(f"INSERT INTO {COLUMNS}", clean_client(row))
        except sqlite3.IntegrityError:
            raise ValueError("that code is already used") from None

    def update_client(self, row: dict, old_code: str | None = None) -> None:
        """Change a client's details, including the code. History moves with it."""
        code, name, phone, filing, opt_in, contact = clean_client(row)
        old_code = old_code or code
        try:
            with closing(self._connect()) as con, con:
                con.execute(
                    "UPDATE clients SET code=?, name=?, phone=?, filing=?, opt_in=?, contact=? "
                    "WHERE code=?", (code, name, phone, filing, opt_in, contact, old_code))
                for table in ("submissions", "messages", "decisions"):
                    con.execute(f"UPDATE {table} SET code=? WHERE code=?", (code, old_code))
        except sqlite3.IntegrityError:
            raise ValueError("that code is already used") from None

    def delete_client(self, code: str) -> None:
        """Remove the client and their history, so a reused code starts clean."""
        with closing(self._connect()) as con, con:
            for table in ("clients", "submissions", "messages", "decisions"):
                con.execute(f"DELETE FROM {table} WHERE code=?", (code,))

    def clients(self) -> list[sqlite3.Row]:
        return self._run("SELECT * FROM clients ORDER BY code")

    def is_submitted(self, code: str, period: str) -> bool:
        return bool(self._run("SELECT 1 FROM submissions WHERE code=? AND period=?", (code, period)))

    def set_submitted(self, code: str, period: str, on: str | None) -> None:
        if on:
            self._run("INSERT OR REPLACE INTO submissions VALUES (?,?,?)", (code, period, on))
        else:
            self._run("DELETE FROM submissions WHERE code=? AND period=?", (code, period))

    def history(self, code: str, period: str, live: bool) -> list[sqlite3.Row]:
        # A dry run also respects real sends; a live run ignores dry-run rows.
        return self._run(
            "SELECT * FROM messages WHERE code=? AND period=? AND live>=? ORDER BY sent_on",
            (code, period, int(live)),
        )

    def claim(self, code: str, period: str, day: str, live: bool, tone: str) -> bool:
        """Reserve today's slot before sending, so two runs cannot double-send."""
        try:
            self._run(
                "INSERT INTO messages VALUES (?,?,?,?,?,'pending','')",
                (code, period, day, int(live), tone),
            )
            return True
        except sqlite3.IntegrityError:
            return False

    def finish(self, code: str, period: str, day: str, live: bool, status: str, detail: str) -> None:
        self._run(
            "UPDATE messages SET status=?, detail=? WHERE code=? AND period=? AND sent_on=? AND live=?",
            (status, detail[:300], code, period, day, int(live)),
        )

    def forget_failed(self, code: str, period: str, day: str, live: bool) -> None:
        self._run(
            "DELETE FROM messages WHERE code=? AND period=? AND sent_on=? AND live=? AND status='failed'",
            (code, period, day, int(live)),
        )

    def log_decision(self, code, period, at, action, tone, source, reason) -> None:
        self._run(
            "INSERT INTO decisions VALUES (?,?,?,?,?,?,?)",
            (code, period, at, action, tone, source, reason[:200]),
        )

    def last_decision(self, code: str, period: str) -> sqlite3.Row | None:
        rows = self._run(
            "SELECT * FROM decisions WHERE code=? AND period=? ORDER BY rowid DESC LIMIT 1",
            (code, period),
        )
        return rows[0] if rows else None
