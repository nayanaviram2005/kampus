# ruff: noqa: E501
"""Counselling follow-ups. Notes are private to the counsellor (the `grievance` role); not even the
Principal or an admin reads them. The student is told only that a follow-up is set, never the note."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import CounsellingNote, Student
from app.notify import service as notify
from app.security.principal import Principal
from app.services.qol import QolError


def _counsellor(who: Principal) -> None:
    if who.kind != "staff" or not who.has_role("grievance"):
        raise eng.NotAllowed("not allowed")


def _d(n: CounsellingNote, s: Student) -> dict:
    return {"id": n.id, "registration_no": s.registration_no, "student": s.full_name, "note": n.note, "follow_up_on": n.follow_up_on.isoformat() if n.follow_up_on else None, "done": n.done, "at": n.created_at.isoformat() if n.created_at else None}


def add(session: Session, who: Principal, registration_no: str, note: str, follow_up_on: date | None) -> dict:
    _counsellor(who)
    s = session.scalar(select(Student).where(Student.registration_no == registration_no))
    if s is None:
        raise QolError("not found")
    note = (note or "").strip()
    if len(note) < 3:
        raise QolError("write the note")
    if follow_up_on and follow_up_on < date.today():
        raise QolError("the follow-up cannot be in the past")
    n = CounsellingNote(student_id=s.id, staff_id=who.id, note=note[:1000], follow_up_on=follow_up_on)
    session.add(n)
    session.flush()
    if follow_up_on:
        notify.enqueue(session, ("student", s.id), "section.update", {"what": "Counselling follow-up", "status": f"set for {follow_up_on:%d %b}", "note": "Please come to the counsellor's office."}, dedupe=f"counsel:{n.id}")
    audit.record(session, actor_kind="staff", actor_key=who.key, action="counselling.noted", object_type="student", object_id=s.registration_no, detail={})  # the note itself is never logged
    return _d(n, s)


def history(session: Session, who: Principal, registration_no: str) -> list[dict]:
    _counsellor(who)
    s = session.scalar(select(Student).where(Student.registration_no == registration_no))
    if s is None:
        raise QolError("not found")
    audit.record(session, actor_kind="staff", actor_key=who.key, action="counselling.read", object_type="student", object_id=s.registration_no, detail={})
    return [_d(n, s) for n in session.scalars(select(CounsellingNote).where(CounsellingNote.student_id == s.id).order_by(CounsellingNote.id.desc()).limit(50))]


def due(session: Session, who: Principal) -> list[dict]:
    _counsellor(who)
    rows = session.execute(
        select(CounsellingNote, Student).join(Student, Student.id == CounsellingNote.student_id)
        .where(CounsellingNote.follow_up_on.is_not(None), CounsellingNote.follow_up_on <= date.today(), CounsellingNote.done.is_(False))
        .order_by(CounsellingNote.follow_up_on)
    )
    return [_d(n, s) for n, s in rows]


def finish(session: Session, who: Principal, nid: int) -> dict:
    _counsellor(who)
    n = session.get(CounsellingNote, nid)
    if n is None:
        raise QolError("not found")
    n.done = True
    return _d(n, session.get(Student, n.student_id))
