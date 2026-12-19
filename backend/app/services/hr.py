# ruff: noqa: E501
"""HR: staff leave balances, who is away, checked when a leave request is made."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import requests as eng
from app.models import ServiceRequest, Staff
from app.security.principal import Principal
from app.services.qol import QolError

# days a year; None = no fixed limit (the HR officer decides case by case)
QUOTA: dict[str, int | None] = {"Casual": 12, "Medical": 10, "Earned": 30, "Duty": None, "Maternity or paternity": 180, "Other": 5}


def _days(a: ServiceRequest) -> tuple[date, date] | None:
    try:
        return date.fromisoformat(a.answers["from"]), date.fromisoformat(a.answers["to"])
    except (KeyError, ValueError, TypeError):
        return None


def validate_leave(session: Session, staff_id: int, answers: dict, today: date | None = None) -> None:
    """Called by the service desk before a staff leave request is stored."""
    d = _days(ServiceRequest(answers=answers))
    if d is None:
        raise QolError("give the first and last day")
    a, b = d
    if b < a:
        raise QolError("the last day is before the first day")
    if (b - a).days + 1 > 180:
        raise QolError("a single request can be at most 180 days")
    for r in session.scalars(select(ServiceRequest).where(ServiceRequest.staff_id == staff_id, ServiceRequest.type == "staff_leave", ServiceRequest.status.in_(("completed", "submitted", "in_progress", "needs_info")))):
        o = _days(r)
        if o and a <= o[1] and b >= o[0]:
            raise QolError(f"these days overlap your leave {r.reference}")
    kind = answers.get("type", "")
    q = QUOTA.get(kind)
    if q is None:
        return
    used = taken(session, staff_id, kind, a.year, include_pending=True)
    want = (b - a).days + 1
    if used + want > q:
        raise QolError(f"{kind} leave: {max(q - used, 0)} day(s) left this year, you asked for {want}")


def taken(session: Session, staff_id: int, kind: str, year: int, include_pending: bool = False) -> int:
    states = ("completed", "submitted", "in_progress", "needs_info") if include_pending else ("completed",)
    n = 0
    for r in session.scalars(select(ServiceRequest).where(ServiceRequest.staff_id == staff_id, ServiceRequest.type == "staff_leave", ServiceRequest.status.in_(states))):
        d = _days(r)
        if d and r.answers.get("type") == kind and d[0].year == year:
            n += (d[1] - d[0]).days + 1
    return n


def balance(session: Session, who: Principal, staff_code: str | None = None, year: int | None = None) -> dict:
    if who.kind != "staff":
        raise eng.NotAllowed("staff only")
    sid, person = who.id, None
    if staff_code and staff_code != who.key:
        if not who.has_role("hr_officer", "principal", "vice_principal", "admin", "super_admin"):
            raise eng.NotAllowed("not allowed")
        person = session.scalar(select(Staff).where(Staff.staff_code == staff_code))
        if person is None:
            raise QolError("not found")
        sid = person.id
    year = year or date.today().year
    rows = []
    for kind, q in QUOTA.items():
        used = taken(session, sid, kind, year)
        pending = taken(session, sid, kind, year, include_pending=True) - used
        rows.append({"type": kind, "quota": q, "taken": used, "pending": pending, "left": None if q is None else max(q - used - pending, 0)})
    return {"year": year, "staff": (person.full_name if person else None), "items": rows}


def away(session: Session, who: Principal, day: date | None = None) -> list[dict]:
    if not who.has_role("hr_officer", "principal", "vice_principal", "admin", "super_admin"):
        raise eng.NotAllowed("not allowed")
    day = day or date.today()
    out = []
    for r in session.scalars(select(ServiceRequest).where(ServiceRequest.type == "staff_leave", ServiceRequest.status == "completed")):
        d = _days(r)
        if d and d[0] <= day <= d[1]:
            s = session.get(Staff, r.staff_id)
            out.append({"staff_code": s.staff_code, "name": s.full_name, "type": r.answers.get("type"), "until": d[1].isoformat(), "substitute": r.answers.get("substitute")})
    return sorted(out, key=lambda x: x["name"])


