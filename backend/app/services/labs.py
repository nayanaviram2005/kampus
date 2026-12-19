# ruff: noqa: E501
"""Lab practical slots. A teacher opens a slot in a named lab with a seat count; students sign up until
it is full, can cancel up to two hours before, and the teacher marks who came."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import LabSignup, LabSlot, Staff, Student
from app.notify import service as notify
from app.security.principal import Principal
from app.services.qol import QolError

TEACH = ("faculty", "hod", "principal", "vice_principal", "admin", "super_admin")
CANCEL_BEFORE = timedelta(hours=2)


def _teacher(who: Principal) -> None:
    if who.kind != "staff" or not who.has_role(*TEACH):
        raise eng.NotAllowed("not allowed")


def _taken(session: Session, slot_id: int) -> int:
    return session.scalar(select(func.count()).select_from(LabSignup).where(LabSignup.slot_id == slot_id)) or 0


def _d(session: Session, s: LabSlot, who: Principal) -> dict:
    t = session.get(Staff, s.teacher_id)
    n = _taken(session, s.id)
    out = {"id": s.id, "lab": s.lab, "title": s.title, "teacher": t.full_name, "starts_at": s.starts_at.isoformat(), "ends_at": s.ends_at.isoformat(), "capacity": s.capacity, "taken": n, "left": max(s.capacity - n, 0), "status": s.status}
    if who.kind == "student":
        out["signed_up"] = session.scalar(select(LabSignup.id).where(LabSignup.slot_id == s.id, LabSignup.student_id == who.id)) is not None
    return out


def create(session: Session, who: Principal, lab: str, title: str, starts_at: datetime, ends_at: datetime, capacity: int) -> dict:
    _teacher(who)
    lab, title = (lab or "").strip(), (title or "").strip()
    if not lab or not title:
        raise QolError("name the lab and the practical")
    if starts_at <= datetime.now(UTC):
        raise QolError("a slot must start in the future")
    if not timedelta(minutes=30) <= ends_at - starts_at <= timedelta(hours=4):
        raise QolError("a slot runs 30 minutes to 4 hours")
    if not 1 <= capacity <= 120:
        raise QolError("seats can be 1 to 120")
    clash = session.scalar(select(LabSlot.id).where(LabSlot.status == "open", LabSlot.starts_at < ends_at, LabSlot.ends_at > starts_at, (LabSlot.lab == lab) | (LabSlot.teacher_id == who.id)))
    if clash:
        raise QolError("the lab or you already have a slot at that time")
    s = LabSlot(teacher_id=who.id, lab=lab[:80], title=title[:120], starts_at=starts_at, ends_at=ends_at, capacity=capacity)
    session.add(s)
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="lab.opened", object_type="lab_slot", object_id=str(s.id), detail={})
    return _d(session, s, who)


def upcoming(session: Session, who: Principal) -> list[dict]:
    q = select(LabSlot).where(LabSlot.status == "open", LabSlot.starts_at > datetime.now(UTC)).order_by(LabSlot.starts_at).limit(100)
    if who.kind == "staff" and not who.has_role("admin", "super_admin", "principal", "vice_principal", "hod"):
        q = q.where(LabSlot.teacher_id == who.id)
    return [_d(session, s, who) for s in session.scalars(q)]


def sign_up(session: Session, who: Principal, slot_id: int) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    s = session.get(LabSlot, slot_id, with_for_update=True)
    if s is None or s.status != "open":
        raise QolError("not found")
    if s.starts_at <= datetime.now(UTC):
        raise QolError("this slot has already started")
    if session.scalar(select(LabSignup.id).where(LabSignup.slot_id == s.id, LabSignup.student_id == who.id)):
        raise QolError("you already have a seat")
    if _taken(session, s.id) >= s.capacity:
        raise QolError("this slot is full")
    other = session.scalar(select(LabSlot.id).join(LabSignup, LabSignup.slot_id == LabSlot.id).where(LabSignup.student_id == who.id, LabSlot.status == "open", LabSlot.starts_at < s.ends_at, LabSlot.ends_at > s.starts_at))
    if other:
        raise QolError("you have another lab slot at that time")
    session.add(LabSignup(slot_id=s.id, student_id=who.id))
    session.flush()
    return _d(session, s, who)


def leave(session: Session, who: Principal, slot_id: int) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    s = session.get(LabSlot, slot_id)
    su = session.scalar(select(LabSignup).where(LabSignup.slot_id == slot_id, LabSignup.student_id == who.id))
    if s is None or su is None:
        raise QolError("not found")
    if s.starts_at - datetime.now(UTC) < CANCEL_BEFORE:
        raise QolError("you can give up a seat until two hours before the slot")
    session.delete(su)
    session.flush()
    return _d(session, s, who)


def _own(session: Session, who: Principal, slot_id: int) -> LabSlot:
    _teacher(who)
    s = session.get(LabSlot, slot_id)
    if s is None or (s.teacher_id != who.id and not who.has_role("admin", "super_admin")):
        raise QolError("not found")
    return s


def roster(session: Session, who: Principal, slot_id: int) -> dict:
    s = _own(session, who, slot_id)
    rows = session.execute(select(LabSignup, Student).join(Student, Student.id == LabSignup.student_id).where(LabSignup.slot_id == s.id).order_by(Student.registration_no))
    return {**_d(session, s, who), "students": [{"registration_no": st.registration_no, "name": st.full_name, "attended": su.attended} for su, st in rows]}


def mark(session: Session, who: Principal, slot_id: int, present: list[str]) -> dict:
    s = _own(session, who, slot_id)
    if s.starts_at > datetime.now(UTC):
        raise QolError("attendance opens when the slot starts")
    here = set(present)
    rows = session.execute(select(LabSignup, Student).join(Student, Student.id == LabSignup.student_id).where(LabSignup.slot_id == s.id)).all()
    unknown = here - {st.registration_no for _, st in rows}
    if unknown:
        raise QolError("some students are not signed up for this slot")
    for su, st in rows:
        su.attended = st.registration_no in here
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="lab.attendance", object_type="lab_slot", object_id=str(s.id), detail={"present": len(here)})
    return roster(session, who, slot_id)


def cancel(session: Session, who: Principal, slot_id: int) -> dict:
    s = _own(session, who, slot_id)
    if s.status == "cancelled":
        raise QolError("already cancelled")
    if s.starts_at <= datetime.now(UTC):
        raise QolError("this slot has already started")
    s.status = "cancelled"
    for sid in session.scalars(select(LabSignup.student_id).where(LabSignup.slot_id == s.id)):
        notify.enqueue(session, ("student", sid), "section.update", {"what": "Lab slot cancelled", "status": s.title, "note": f"{s.lab}, {s.starts_at:%d %b %H:%M}"}, dedupe=f"lab:{s.id}:{sid}")
    audit.record(session, actor_kind="staff", actor_key=who.key, action="lab.cancelled", object_type="lab_slot", object_id=str(s.id), detail={})
    return _d(session, s, who)


def mine(session: Session, who: Principal) -> list[dict]:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    rows = session.scalars(select(LabSlot).join(LabSignup, LabSignup.slot_id == LabSlot.id).where(LabSignup.student_id == who.id, LabSlot.status == "open", LabSlot.ends_at > datetime.now(UTC)).order_by(LabSlot.starts_at))
    return [_d(session, s, who) for s in rows]
