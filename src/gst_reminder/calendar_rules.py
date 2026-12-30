"""Which period is pending and when it is due. Pure functions, no I/O.

Check the GST portal for extensions and change the days below if needed.
"""

from dataclasses import dataclass
from datetime import date

GSTR1_DUE = {"monthly": 11, "quarterly": 13}
# Quarterly GSTR-3B is the 22nd or 24th by state; 22 is the safer choice.
GSTR3B_DUE = {"monthly": 20, "quarterly": 22}


@dataclass(frozen=True)
class Cycle:
    period: str  # "2026-12" or "2026-10..2026-12"
    label: str  # "December 2026"
    target: str  # "GSTR-1" or "GSTR-3B"
    due: date
    days_left: int


def latest_cycle(today: date, filing: str) -> Cycle:
    """The most recently ended period, even if overdue (days_left is then negative)."""
    year, month = today.year, today.month
    while True:  # step back to the latest month (or quarter end) that has finished
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
        if filing == "monthly" or month % 3 == 0:
            break

    if filing == "quarterly":
        first = date(year, month - 2, 1)
        period = f"{first:%Y-%m}..{year}-{month:02d}"
        label = f"{first:%B} to {date(year, month, 1):%B %Y}"
    else:
        period = f"{year}-{month:02d}"
        label = f"{date(year, month, 1):%B %Y}"

    due_year, due_month = (year, month + 1) if month < 12 else (year + 1, 1)
    target, due = "GSTR-1", date(due_year, due_month, GSTR1_DUE[filing])
    if today > due:
        target, due = "GSTR-3B", date(due_year, due_month, GSTR3B_DUE[filing])
    return Cycle(period, label, target, due, (due - today).days)


def month_period(month: str, filing: str) -> str | None:
    """Period key for a bills month "YYYY-MM"; None if quarterly and mid-quarter."""
    year, m = int(month[:4]), int(month[5:7])
    if filing == "monthly":
        return month
    return None if m % 3 else f"{year}-{m - 2:02d}..{month}"


def current_cycle(today: date, filing: str) -> Cycle | None:
    """Return the cycle to remind about today, or None if the window is closed."""
    cycle = latest_cycle(today, filing)
    # Reminders run only in the month the return is due.
    open_now = (cycle.due.year, cycle.due.month) == (today.year, today.month)
    return cycle if open_now and cycle.days_left >= 0 else None
