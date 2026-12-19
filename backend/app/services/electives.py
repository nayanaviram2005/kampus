# ruff: noqa: E501
"""Electives: seats, one choice per group, add and drop until the window closes."""

import csv
import io
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Branch, ElectiveChoice, ElectiveOffering, Student, Subject
from app.security.principal import Principal
from app.services.qol import QolError


def _manage(session: Session, who: Principal, subject: Subject) -> None:
    if who.has_role("admin", "super_admin", "principal", "vice_principal"):
        return
    br = session.get(Branch, subject.branch_id)
    if not any(s.role == "hod" and s.department_id == br.department_id for s in who.scopes):
        raise eng.NotAllowed("not allowed")


def _taken(session: Session, oid: int) -> int:
    return session.scalar(select(func.count()).select_from(ElectiveChoice).where(ElectiveChoice.offering_id == oid, ElectiveChoice.status == "enrolled")) or 0


def create(session: Session, who: Principal, subject_id: int, term: str, group_name: str, seats: int, closes_on: date) -> dict:
    sub = session.get(Subject, subject_id)
    if sub is None:
        raise QolError("no such subject")
    _manage(session, who, sub)
    if seats < 1 or not term.strip() or not group_name.strip() or closes_on < date.today():
        raise QolError("give a term, a group, at least one seat and a closing date in the future")
    if session.scalar(select(ElectiveOffering.id).where(ElectiveOffering.subject_id == subject_id, ElectiveOffering.term == term.strip())):
        raise QolError("this subject is already offered for the term")
    o = ElectiveOffering(subject_id=subject_id, term=term.strip()[:10], group_name=group_name.strip()[:60], seats=seats, closes_on=closes_on)
    session.add(o)
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="elective.offered", object_type="elective_offering", object_id=str(o.id), detail={"subject": sub.code})
    return _d(session, o)


def _d(session: Session, o: ElectiveOffering, student_id: int | None = None) -> dict:
    sub = session.get(Subject, o.subject_id)
    taken = _taken(session, o.id)
    out = {"id": o.id, "code": sub.code, "name": sub.name, "credits": sub.credits, "term": o.term, "group": o.group_name, "seats": o.seats, "taken": taken, "left": max(o.seats - taken, 0), "closes_on": o.closes_on.isoformat(), "open": o.closes_on >= date.today()}
    if student_id is not None:
        c = session.get(ElectiveChoice, (o.id, student_id))
        out["mine"] = c.status if c else None
    return out


def listing(session: Session, who: Principal) -> list[dict]:
    if who.kind == "student":
        s = session.get(Student, who.id)
        rows = session.scalars(select(ElectiveOffering).join(Subject, Subject.id == ElectiveOffering.subject_id).where(Subject.branch_id == s.branch_id).order_by(ElectiveOffering.group_name, Subject.code))
        return [_d(session, o, s.id) for o in rows]
    rows = session.scalars(select(ElectiveOffering).order_by(ElectiveOffering.id.desc()).limit(100))
    return [_d(session, o) for o in rows]


def enrol(session: Session, who: Principal, oid: int) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    s = session.get(Student, who.id)
    o = session.get(ElectiveOffering, oid, with_for_update=True)
    sub = session.get(Subject, o.subject_id) if o else None
    if o is None or sub.branch_id != s.branch_id:
        raise QolError("not found")
    if s.academic_status != "active":
        raise QolError("electives are for active students")
    if o.closes_on < date.today():
        raise QolError("the window to add or drop this elective has closed")
    mine = session.get(ElectiveChoice, (o.id, s.id))
    if mine and mine.status == "enrolled":
        raise QolError("you have already taken this elective")
    same_group = session.scalar(select(func.count()).select_from(ElectiveChoice).join(ElectiveOffering, ElectiveOffering.id == ElectiveChoice.offering_id).where(ElectiveChoice.student_id == s.id, ElectiveChoice.status == "enrolled", ElectiveOffering.group_name == o.group_name, ElectiveOffering.term == o.term))
    if same_group:
        raise QolError(f"you already have a {o.group_name}; drop it first to switch")
    if _taken(session, o.id) >= o.seats:
        raise QolError("this elective is full")
    if mine:
        mine.status = "enrolled"
    else:
        session.add(ElectiveChoice(offering_id=o.id, student_id=s.id))
    session.flush()
    audit.record(session, actor_kind="student", actor_key=who.key, action="elective.enrolled", object_type="elective_offering", object_id=str(o.id), detail={})
    return _d(session, o, s.id)


def drop(session: Session, who: Principal, oid: int) -> dict:
    o = session.get(ElectiveOffering, oid)
    c = session.get(ElectiveChoice, (oid, who.id)) if who.kind == "student" else None
    if o is None or c is None or c.status != "enrolled":
        raise QolError("not found")
    if o.closes_on < date.today():
        raise QolError("the window to add or drop this elective has closed")
    c.status = "dropped"
    audit.record(session, actor_kind="student", actor_key=who.key, action="elective.dropped", object_type="elective_offering", object_id=str(o.id), detail={})
    return _d(session, o, who.id)


def roster_csv(session: Session, who: Principal, oid: int) -> str:
    o = session.get(ElectiveOffering, oid)
    if o is None:
        raise QolError("not found")
    _manage(session, who, session.get(Subject, o.subject_id))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["registration_no", "name"])
    for st in session.scalars(select(Student).join(ElectiveChoice, ElectiveChoice.student_id == Student.id).where(ElectiveChoice.offering_id == oid, ElectiveChoice.status == "enrolled").order_by(Student.registration_no)):
        w.writerow([st.registration_no, st.full_name])
    return buf.getvalue()
