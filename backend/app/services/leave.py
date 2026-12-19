# ruff: noqa: E501
"""Asking for leave and deciding on it."""

from datetime import date, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.engine import requests as eng
from app.models import LeaveApplication, Request, Student
from app.notify import service as notify
from app.security.principal import Principal
from app.workflows import leave as wf

OPEN = ("submitted", "approved")


class LeaveError(eng.EngineError):
    pass


def apply(
    session: Session, who: Principal, *, ltype: str, from_day: date, to_day: date, reason: str,
    medical_note: str | None = None, today: date | None = None,
) -> Request:  # fmt: skip
    if who.kind != "student":
        raise eng.NotAllowed("only students ask for leave")
    today = today or date.today()
    reason = (reason or "").strip()
    if ltype not in wf.TYPES:
        raise LeaveError(f"type must be one of {sorted(wf.TYPES)}")
    if not 5 <= len(reason) <= 300:
        raise LeaveError("say why, in a sentence")
    if to_day < from_day:
        raise LeaveError("the last day is before the first day")
    n = (to_day - from_day).days + 1
    if n > wf.MAX_DAYS:
        raise LeaveError(f"leave is for up to {wf.MAX_DAYS} days at a time")
    if from_day < today - timedelta(days=7) and ltype != "medical":
        raise LeaveError("only medical leave can be asked for after more than a week")
    if ltype == "medical" and n > 3 and not (medical_note or "").strip():
        raise LeaveError("for medical leave over 3 days, give the doctor's name or the clinic")
    stu = session.get(Student, who.id)
    if stu.academic_status != "active":
        raise LeaveError("leave is for active students")
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": 7_000_000 + stu.id})
    for r in session.scalars(
        select(Request).where(Request.kind == wf.KIND, Request.requester_student_id == stu.id,
                              Request.status.in_(OPEN))
    ):  # fmt: skip
        a, b = date.fromisoformat(r.payload["from_day"]), date.fromisoformat(r.payload["to_day"])
        if from_day <= b and to_day >= a:
            raise LeaveError(f"these days overlap your leave {r.reference}")
    req = eng.create_request(
        session, kind=wf.KIND, requester_student_id=stu.id, actor=who,
        payload={"type": ltype, "from_day": from_day.isoformat(), "to_day": to_day.isoformat(),
                 "days": n, "reason": reason, "medical_note": (medical_note or "").strip() or None},
    )  # fmt: skip
    deciders = {stu.proctor_id} - {None}
    for sid in deciders:
        notify.enqueue(session, ("staff", sid), "leave.new",
                       {"reference": req.reference, "student": stu.full_name, "days": n},
                       dedupe=f"{req.reference}:new:{sid}", request_id=req.id)  # fmt: skip
    return req


def can_view(session: Session, who: Principal, req: Request) -> bool:
    if who.kind == "student":
        return who.id == req.requester_student_id
    return wf.can_decide(session, who, req)


def list_for(session: Session, who: Principal, status: str | None = None) -> list[Request]:
    stmt = select(Request).where(Request.kind == wf.KIND)
    if who.kind == "student":
        stmt = stmt.where(Request.requester_student_id == who.id)
    if status:
        stmt = stmt.where(Request.status == status)
    rows = session.scalars(stmt.order_by(Request.id.desc()).limit(200)).all()
    return [r for r in rows if can_view(session, who, r)][:60]


def summary(session: Session, req: Request) -> dict:
    stu = session.get(Student, req.requester_student_id)
    p = req.payload
    return {
        "reference": req.reference, "type": p["type"], "title": wf.TYPES[p["type"]],
        "from_day": p["from_day"], "to_day": p["to_day"], "days": p["days"], "reason": p["reason"],
        "medical_note": p.get("medical_note"), "status": req.status, "version": req.version,
        "student": stu.full_name, "registration_no": stu.registration_no,
        "created_at": req.created_at.isoformat(),
    }  # fmt: skip


def on_leave(session: Session, student_id: int, day: date) -> bool:
    return session.get(LeaveApplication, (student_id, day)) is not None


_ = datetime
