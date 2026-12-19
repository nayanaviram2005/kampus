"""Office days. A certificate that is due "in 48 hours" does not run down over Sunday or Diwali."""

from datetime import UTC, date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Holiday

IST = timezone(timedelta(hours=5, minutes=30), "IST")


def shut_days(session: Session, start: date, end: date) -> set[date]:
    holidays = set(session.scalars(select(Holiday.day).where(Holiday.day.between(start, end))))
    d, out = start, set()
    while d <= end:
        if d.weekday() == 6 or d in holidays:  # Sundays are always shut
            out.add(d)
        d += timedelta(days=1)
    return out


def add_office_hours(session: Session, start: datetime, hours: float) -> datetime:
    """`start` + `hours`, pushed forward one day for every shut day the span crosses."""
    due = start + timedelta(hours=hours)
    for _ in range(30):  # a long holiday block can extend the span, so look again
        shut = shut_days(session, start.astimezone(IST).date(), due.astimezone(IST).date())
        pushed = start + timedelta(hours=hours, days=len(shut))
        if pushed == due:
            break
        due = pushed
    # never land the deadline on a shut day itself
    while due.astimezone(IST).date() in shut_days(
        session, due.astimezone(IST).date(), due.astimezone(IST).date()
    ):
        due += timedelta(days=1)
    return due.astimezone(UTC)
