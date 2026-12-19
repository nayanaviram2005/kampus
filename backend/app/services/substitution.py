# ruff: noqa: E501
"""Substitute teachers. When a teacher is on approved leave, the HoD (for their department), the
Principal or an admin picks someone free to cover each class; the substitute and the timetable both
show it. Nobody is double booked: the substitute must have no class of their own, and no other
cover, in that period."""

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import ServiceRequest, Staff, Subject, Substitution, Teaching, TimetableSlot
from app.notify import service as notify
from app.security.principal import Principal
from app.services import hr
from app.services.qol import QolError

BOSS = ("principal", "vice_principal", "admin", "super_admin")


def _may(who: Principal) -> None:
    if who.kind != "staff" or not who.has_role("hod", *BOSS):
        raise eng.NotAllowed("not allowed")


def _depts(who: Principal) -> set[int] | None:
    if who.has_role(*BOSS):
        return None
    return {s.department_id for s in who.scopes if s.role == "hod" and s.department_id}


def _away(session: Session, day: date) -> set[int]:
    out = set()
    for r in session.scalars(select(ServiceRequest).where(ServiceRequest.type == "staff_leave", ServiceRequest.status == "completed")):
        d = hr._days(r)
        if d and d[0] <= day <= d[1] and r.staff_id:
            out.add(r.staff_id)
    return out


def _busy(session: Session, staff_id: int, day: date, period: int) -> bool:
    own = session.scalar(select(TimetableSlot.id).join(Teaching, Teaching.id == TimetableSlot.teaching_id).where(Teaching.faculty_staff_id == staff_id, TimetableSlot.weekday == day.weekday(), TimetableSlot.period == period))
    cover = session.scalar(select(Substitution.id).where(Substitution.substitute_staff_id == staff_id, Substitution.on_date == day, Substitution.period == period))
    return bool(own or cover)


def _label(session: Session, t: Teaching) -> str:
    return session.get(Subject, t.subject_id).name


def needing_cover(session: Session, who: Principal, day: date) -> list[dict]:
    """Classes of teachers on approved leave that day that nobody covers yet."""
    _may(who)
    if not date.today() <= day <= date.today() + timedelta(days=60):
        raise QolError("choose a day from today to 60 days ahead")
    depts = _depts(who)
    gone = _away(session, day)
    if not gone:
        return []
    rows = session.execute(select(TimetableSlot, Teaching, Staff).join(Teaching, Teaching.id == TimetableSlot.teaching_id).join(Staff, Staff.id == Teaching.faculty_staff_id).where(Teaching.faculty_staff_id.in_(gone), TimetableSlot.weekday == day.weekday()).order_by(TimetableSlot.period))
    out = []
    for slot, t, st in rows:
        if depts is not None and st.department_id not in depts:
            continue
        sub = session.scalar(select(Substitution).where(Substitution.teaching_id == t.id, Substitution.on_date == day, Substitution.period == slot.period))
        out.append({"teaching_id": t.id, "period": slot.period, "subject": _label(session, t), "teacher": st.full_name, "room": slot.room, "substitute": session.get(Staff, sub.substitute_staff_id).full_name if sub else None, "substitution_id": sub.id if sub else None})
    return out


def free_teachers(session: Session, who: Principal, day: date, period: int) -> list[dict]:
    _may(who)
    gone = _away(session, day)
    rows = session.scalars(select(Staff).where(Staff.staff_kind == "teacher", Staff.status == "active").order_by(Staff.full_name))
    return [{"staff_code": s.staff_code, "name": s.full_name} for s in rows if s.id not in gone and not _busy(session, s.id, day, period)]


def assign(session: Session, who: Principal, teaching_id: int, day: date, period: int, substitute_code: str) -> dict:
    _may(who)
    if not date.today() <= day <= date.today() + timedelta(days=60):
        raise QolError("choose a day from today to 60 days ahead")
    t = session.get(Teaching, teaching_id)
    slot = session.scalar(select(TimetableSlot).where(TimetableSlot.teaching_id == teaching_id, TimetableSlot.weekday == day.weekday(), TimetableSlot.period == period))
    if t is None or slot is None:
        raise QolError("that class is not held at that period on that day")
    owner = session.get(Staff, t.faculty_staff_id)
    depts = _depts(who)
    if depts is not None and owner.department_id not in depts:
        raise eng.NotAllowed("not allowed")
    sub = session.scalar(select(Staff).where(Staff.staff_code == (substitute_code or "").strip()))
    if sub is None or sub.staff_kind != "teacher" or sub.status != "active":
        raise QolError("choose an active teacher as the substitute")
    if sub.id == owner.id:
        raise QolError("the substitute cannot be the teacher being replaced")
    if sub.id in _away(session, day):
        raise QolError("that teacher is on leave that day")
    if _busy(session, sub.id, day, period):
        raise QolError("that teacher already has a class or cover in that period")
    if session.scalar(select(Substitution.id).where(Substitution.teaching_id == t.id, Substitution.on_date == day, Substitution.period == period)):
        raise QolError("this class already has cover; remove it first")
    row = Substitution(teaching_id=t.id, on_date=day, period=period, substitute_staff_id=sub.id, assigned_by_staff_id=who.id)
    session.add(row)
    session.flush()
    notify.enqueue(session, ("staff", sub.id), "section.update", {"what": "Cover assigned", "status": f"{day:%d %b}, period {period}", "note": f"{_label(session, t)} for {owner.full_name}"}, dedupe=f"sub:{row.id}")
    audit.record(session, actor_kind="staff", actor_key=who.key, action="substitution.assigned", object_type="substitution", object_id=str(row.id), detail={})
    return {"id": row.id, "on_date": day.isoformat(), "period": period, "substitute": sub.full_name}


def remove(session: Session, who: Principal, sub_id: int) -> None:
    _may(who)
    row = session.get(Substitution, sub_id)
    if row is None:
        raise QolError("not found")
    owner = session.get(Staff, session.get(Teaching, row.teaching_id).faculty_staff_id)
    depts = _depts(who)
    if depts is not None and owner.department_id not in depts:
        raise eng.NotAllowed("not allowed")
    if row.on_date < date.today():
        raise QolError("past cover cannot be changed")
    session.delete(row)
    audit.record(session, actor_kind="staff", actor_key=who.key, action="substitution.removed", object_type="substitution", object_id=str(sub_id), detail={})


def covers(session: Session, start: date, end: date, tids: list[int] | None = None, substitute_id: int | None = None) -> list[Substitution]:
    q = select(Substitution).where(Substitution.on_date.between(start, end))
    if tids is not None:
        q = q.where(Substitution.teaching_id.in_(tids))
    if substitute_id is not None:
        q = q.where(Substitution.substitute_staff_id == substitute_id)
    return list(session.scalars(q))
