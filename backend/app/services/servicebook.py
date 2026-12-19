# ruff: noqa: E501
"""The staff service book: a dated, append-only record of joining, promotions, postings and awards.

Staff read their own; HR, the Principal and admins read anyone's and add lines."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import ServiceEntry, Staff
from app.security.principal import Principal
from app.services.qol import QolError

KINDS = ("joining", "promotion", "posting", "training", "award", "increment", "other")


def _keeper(who: Principal) -> bool:
    return who.kind == "staff" and who.has_role("hr_officer", "principal", "vice_principal", "admin", "super_admin")


def _d(e: ServiceEntry) -> dict:
    return {"id": e.id, "kind": e.kind, "title": e.title, "on": e.on_date.isoformat(), "note": e.note}


def _staff(session: Session, code: str) -> Staff:
    s = session.scalar(select(Staff).where(Staff.staff_code == code))
    if s is None:
        raise QolError("not found")
    return s


def book(session: Session, who: Principal, staff_code: str | None = None) -> dict:
    if who.kind != "staff":
        raise eng.NotAllowed("staff only")
    if staff_code is None:
        s = session.get(Staff, who.id)
    else:
        if not _keeper(who):
            raise eng.NotAllowed("not allowed")
        s = _staff(session, staff_code)
    rows = session.scalars(select(ServiceEntry).where(ServiceEntry.staff_id == s.id).order_by(ServiceEntry.on_date, ServiceEntry.id))
    return {"staff_code": s.staff_code, "name": s.full_name, "entries": [_d(e) for e in rows]}


def add(session: Session, who: Principal, staff_code: str, kind: str, title: str, on: date, note: str | None) -> dict:
    if not _keeper(who):
        raise eng.NotAllowed("not allowed")
    s = _staff(session, staff_code)
    title = (title or "").strip()
    if kind not in KINDS:
        raise QolError("choose a kind of entry")
    if not 3 <= len(title) <= 140:
        raise QolError("give the entry a short title")
    if on > date.today():
        raise QolError("an entry cannot be dated in the future")
    e = ServiceEntry(staff_id=s.id, kind=kind, title=title, on_date=on, note=(note or "").strip()[:400] or None, added_by_staff_id=who.id)
    session.add(e)
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="servicebook.added", object_type="staff", object_id=s.staff_code, detail={"kind": kind})
    return _d(e)
