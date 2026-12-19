# ruff: noqa: E501
"""NSS, NCC, sports squads and cultural groups: enrol, log hours, completion."""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import ActivityEnrolment, ActivityHours, ActivityProgram, Student
from app.notify import service as notify
from app.security.principal import Principal
from app.services.qol import QolError

KINDS = ("nss", "ncc", "sports", "cultural", "other")


def _may(who: Principal) -> None:
    if not who.has_role("activities", "principal", "vice_principal", "admin", "super_admin"):
        raise eng.NotAllowed("not allowed")


def _enrolled(session: Session, pid: int) -> int:
    return session.scalar(select(func.count()).select_from(ActivityEnrolment).where(ActivityEnrolment.program_id == pid, ActivityEnrolment.status == "enrolled")) or 0


def _hours(session: Session, pid: int, sid: int) -> int:
    return session.scalar(select(func.coalesce(func.sum(ActivityHours.hours), 0)).where(ActivityHours.program_id == pid, ActivityHours.student_id == sid)) or 0


def create(session: Session, who: Principal, name: str, kind: str, description: str, seats: int | None, hours_needed: int | None) -> dict:
    _may(who)
    name = (name or "").strip()
    if not name or kind not in KINDS or (seats is not None and seats < 1) or (hours_needed is not None and hours_needed < 1):
        raise QolError("give a name, a kind, and positive numbers for seats and hours")
    if session.scalar(select(ActivityProgram.id).where(ActivityProgram.name == name)):
        raise QolError("a programme with this name exists")
    p = ActivityProgram(name=name[:80], kind=kind, description=(description or "")[:1000], seats=seats, hours_needed=hours_needed)
    session.add(p)
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="activity.created", object_type="activity_program", object_id=str(p.id), detail={"name": name})
    return _d(session, p)


def _d(session: Session, p: ActivityProgram, student_id: int | None = None) -> dict:
    n = _enrolled(session, p.id)
    out = {"id": p.id, "name": p.name, "kind": p.kind, "description": p.description, "seats": p.seats, "enrolled": n, "left": None if p.seats is None else max(p.seats - n, 0), "hours_needed": p.hours_needed}
    if student_id is not None:
        e = session.get(ActivityEnrolment, (p.id, student_id))
        out["mine"] = e.status if e else None
        if e and e.status == "enrolled":
            h = _hours(session, p.id, student_id)
            out["hours"] = h
            out["complete"] = bool(p.hours_needed and h >= p.hours_needed)
    return out


def listing(session: Session, who: Principal) -> list[dict]:
    sid = who.id if who.kind == "student" else None
    return [_d(session, p, sid) for p in session.scalars(select(ActivityProgram).where(ActivityProgram.active).order_by(ActivityProgram.kind, ActivityProgram.name))]


def enrol(session: Session, who: Principal, pid: int) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    p = session.get(ActivityProgram, pid, with_for_update=True)
    if p is None or not p.active:
        raise QolError("not found")
    if session.get(Student, who.id).academic_status != "active":
        raise QolError("enrolment is for active students")
    e = session.get(ActivityEnrolment, (pid, who.id))
    if e and e.status == "enrolled":
        raise QolError("you are already enrolled")
    if p.seats is not None and _enrolled(session, pid) >= p.seats:
        raise QolError("this programme is full")
    if e:
        e.status = "enrolled"
    else:
        session.add(ActivityEnrolment(program_id=pid, student_id=who.id))
    session.flush()
    return _d(session, p, who.id)


def withdraw(session: Session, who: Principal, pid: int) -> dict:
    e = session.get(ActivityEnrolment, (pid, who.id)) if who.kind == "student" else None
    if e is None or e.status != "enrolled":
        raise QolError("not found")
    e.status = "withdrawn"
    return _d(session, session.get(ActivityProgram, pid), who.id)


def log_hours(session: Session, who: Principal, pid: int, registration_no: str, day: date, hours: int, what: str) -> dict:
    _may(who)
    p = session.get(ActivityProgram, pid)
    s = session.scalar(select(Student).where(Student.registration_no == (registration_no or "").strip()))
    e = session.get(ActivityEnrolment, (pid, s.id)) if s else None
    if p is None or e is None or e.status != "enrolled":
        raise QolError("that student is not enrolled in this programme")
    if not 1 <= hours <= 12 or not (what or "").strip() or day > date.today():
        raise QolError("1 to 12 hours, a description, and a day that is not in the future")
    before = _hours(session, pid, s.id)
    session.add(ActivityHours(program_id=pid, student_id=s.id, day=day, hours=hours, what=what.strip()[:160], logged_by_staff_id=who.id))
    session.flush()
    after = before + hours
    if p.hours_needed and before < p.hours_needed <= after:
        notify.enqueue(session, ("student", s.id), "section.update", {"what": p.name, "status": "hours complete", "note": "You have the hours needed for the completion certificate."}, dedupe=f"act:{pid}:{s.id}:done")
    audit.record(session, actor_kind="staff", actor_key=who.key, action="activity.hours", object_type="activity_program", object_id=str(pid), detail={"student": s.registration_no, "hours": hours})
    return {"total": after, "needed": p.hours_needed}


def roster(session: Session, who: Principal, pid: int) -> list[dict]:
    _may(who)
    rows = session.execute(select(Student, ActivityEnrolment).join(ActivityEnrolment, ActivityEnrolment.student_id == Student.id).where(ActivityEnrolment.program_id == pid, ActivityEnrolment.status == "enrolled").order_by(Student.registration_no)).all()
    p = session.get(ActivityProgram, pid)
    return [{"registration_no": s.registration_no, "name": s.full_name, "hours": _hours(session, pid, s.id), "complete": bool(p.hours_needed and _hours(session, pid, s.id) >= p.hours_needed)} for s, _ in rows]


def certificate(session: Session, who: Principal, pid: int) -> dict:
    """The completion certificate for a programme, once the hours needed are logged."""
    from app.security import qr

    if who.kind != "student":
        raise eng.NotAllowed("students only")
    p = session.get(ActivityProgram, pid)
    e = session.get(ActivityEnrolment, (pid, who.id))
    if p is None or e is None:
        raise QolError("not found")
    h = _hours(session, pid, who.id)
    if not p.hours_needed or h < p.hours_needed:
        raise QolError(f"the certificate is ready after {p.hours_needed or 'the required'} hours; you have {h}")
    s = session.get(Student, who.id)
    first, last = session.execute(select(func.min(ActivityHours.day), func.max(ActivityHours.day)).where(ActivityHours.program_id == pid, ActivityHours.student_id == who.id)).one()
    return {"programme": p.name, "kind": p.kind, "student": s.full_name, "registration_no": s.registration_no, "hours": h, "from": first.isoformat(), "to": last.isoformat(), "issued_on": date.today().isoformat(), "verify_code": qr.issue_volunteer(pid, s.registration_no, h)}


def verify_certificate(session: Session, code: str) -> dict:
    """Public check of a printed volunteer certificate; says only what a verifier needs."""
    from app.security import qr

    try:
        pid, reg, hours = qr.verify_volunteer(code)
    except qr.BadToken:
        return {"valid": False, "reason": "This code is not genuine."}
    s = session.scalar(select(Student).where(Student.registration_no == reg))
    p = session.get(ActivityProgram, pid)
    if s is None or p is None or _hours(session, pid, s.id) < hours:
        return {"valid": False, "reason": "No such record."}
    last = session.scalar(select(func.max(ActivityHours.day)).where(ActivityHours.program_id == pid, ActivityHours.student_id == s.id))
    return {"valid": True, "certificate_no": f"VOL-{pid}-{reg[-4:]}", "title": f"{p.name}: {hours} hours completed", "student": s.full_name, "registration_no_masked": reg[:4] + "****" + reg[-2:], "issued_on": last.isoformat() if last else "", "hours": hours}
