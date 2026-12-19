# ruff: noqa: E501
"""Convocation: the alumni cell opens a ceremony; students who have finished (or are in the last
year) register with guests and a gown size, until the closing date."""

import csv
import io
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Convocation, ConvocationReg, Student
from app.security.principal import Principal
from app.services.qol import QolError

SIZES = ("S", "M", "L", "XL")


def _may(who: Principal) -> None:
    if who.kind != "staff" or not who.has_role("alumni", "principal", "admin", "super_admin"):
        raise eng.NotAllowed("not allowed")


def _eligible(s: Student) -> bool:
    if s.academic_status == "passed_out":
        return True
    return s.academic_status == "active" and (date.today() - s.first_admission_date).days >= 365 * 4 - 60


def _d(session: Session, c: Convocation) -> dict:
    n = session.scalar(select(func.count()).select_from(ConvocationReg).where(ConvocationReg.convocation_id == c.id, ConvocationReg.status != "withdrawn"))
    return {"id": c.id, "title": c.title, "held_on": c.held_on.isoformat(), "closes": c.registration_closes.isoformat(), "venue": c.venue, "max_guests": c.max_guests, "registered": n, "open": date.today() <= c.registration_closes}


def create(session: Session, who: Principal, title: str, held_on: date, closes: date, venue: str, max_guests: int) -> dict:
    _may(who)
    if not title.strip() or not venue.strip():
        raise QolError("give the ceremony a title and a venue")
    if closes >= held_on:
        raise QolError("registration must close before the ceremony")
    if held_on <= date.today():
        raise QolError("the ceremony must be in the future")
    if not 0 <= max_guests <= 5:
        raise QolError("guests can be 0 to 5")
    c = Convocation(title=title.strip()[:120], held_on=held_on, registration_closes=closes, venue=venue.strip()[:120], max_guests=max_guests, created_by_staff_id=who.id)
    session.add(c)
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="convocation.created", object_type="convocation", object_id=str(c.id), detail={})
    return _d(session, c)


def listing(session: Session, who: Principal) -> list[dict]:
    cutoff = date.today()
    rows = session.scalars(select(Convocation).where(Convocation.held_on >= cutoff).order_by(Convocation.held_on))
    out = []
    for c in rows:
        d = _d(session, c)
        if who.kind == "student":
            r = session.scalar(select(ConvocationReg).where(ConvocationReg.convocation_id == c.id, ConvocationReg.student_id == who.id))
            d["mine"] = {"status": r.status, "guests": r.guests, "gown_size": r.gown_size} if r else None
        out.append(d)
    return out


def _student(session: Session, who: Principal) -> Student:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    return session.get(Student, who.id)


def register(session: Session, who: Principal, cid: int, guests: int, gown_size: str | None) -> dict:
    student = _student(session, who)
    c = session.get(Convocation, cid)
    if c is None:
        raise QolError("not found")
    if not _eligible(student):
        raise QolError("convocation is for students who have finished, or are in the last year")
    if date.today() > c.registration_closes:
        raise QolError("registration is closed")
    if not 0 <= guests <= c.max_guests:
        raise QolError(f"you can bring up to {c.max_guests} guests")
    if gown_size and gown_size not in SIZES:
        raise QolError("choose a gown size")
    r = session.scalar(select(ConvocationReg).where(ConvocationReg.convocation_id == cid, ConvocationReg.student_id == student.id))
    if r is None:
        r = ConvocationReg(convocation_id=cid, student_id=student.id)
        session.add(r)
    r.guests, r.gown_size, r.status = guests, gown_size, "registered"
    session.flush()
    audit.record(session, actor_kind="student", actor_key=student.registration_no, action="convocation.registered", object_type="convocation", object_id=str(cid), detail={"guests": guests})
    return {"status": r.status, "guests": r.guests, "gown_size": r.gown_size}


def withdraw(session: Session, who: Principal, cid: int) -> None:
    student = _student(session, who)
    c = session.get(Convocation, cid)
    r = session.scalar(select(ConvocationReg).where(ConvocationReg.convocation_id == cid, ConvocationReg.student_id == student.id))
    if c is None or r is None or r.status != "registered":
        raise QolError("not found")
    if date.today() > c.registration_closes:
        raise QolError("registration is closed; ask the alumni cell")
    r.status = "withdrawn"


def report_csv(session: Session, who: Principal, cid: int) -> str:
    _may(who)
    if session.get(Convocation, cid) is None:
        raise QolError("not found")
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["registration_no", "name", "guests", "gown", "status"])
    rows = session.execute(select(ConvocationReg, Student).join(Student, Student.id == ConvocationReg.student_id).where(ConvocationReg.convocation_id == cid, ConvocationReg.status != "withdrawn").order_by(Student.registration_no))
    for r, s in rows:
        w.writerow([s.registration_no, s.full_name, r.guests, r.gown_size or "", r.status])
    return out.getvalue()
