"""Private reports. Visible only to the grievance officer and the Principal; the student can
choose to stay anonymous to them (we still keep the link so the answer can reach the student)."""

from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Request, Student
from app.security.principal import Principal
from app.workflows import grievance as wf


class GrievanceError(eng.EngineError):
    pass


def create(
    session: Session, who: Principal, *, gtype: str, text_: str, anonymous: bool,
    about: str | None = None, now: datetime | None = None,
) -> Request:  # fmt: skip
    if who.kind != "student":
        raise eng.NotAllowed("only students file private reports")
    if gtype not in wf.TYPES:
        raise GrievanceError(f"type must be one of {sorted(wf.TYPES)}")
    text_ = (text_ or "").strip()
    if not 15 <= len(text_) <= 3000:
        raise GrievanceError("describe what happened (15 to 3000 characters)")
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": 9_000_000 + who.id})
    return eng.create_request(
        session, kind=wf.KIND, requester_student_id=who.id, actor=who, now=now,
        priority="high",
        payload={"type": gtype, "text": text_, "anonymous": anonymous,
                 "about": (about or "").strip()[:120] or None},
    )  # fmt: skip


def can_view(who: Principal, req: Request) -> bool:
    if who.kind == "student":
        return who.id == req.requester_student_id
    return who.has_role(*wf.HANDLERS)  # not admin, not warden: that is the point


def summary(session: Session, who: Principal, req: Request) -> dict:
    anon = req.payload.get("anonymous") and who.kind == "staff"
    student = None
    if not anon:
        s = session.get(Student, req.requester_student_id)
        student = {"name": s.full_name, "registration_no": s.registration_no}
        if who.kind == "staff":
            audit.record(
                session, actor_kind="staff", actor_key=who.key, action="grievance.view_identity",
                object_type="request", object_id=req.reference,
            )  # fmt: skip
    return {
        "reference": req.reference, "type": req.payload["type"],
        "title": wf.TYPES[req.payload["type"]], "text": req.payload["text"],
        "about": req.payload.get("about"), "anonymous": bool(req.payload.get("anonymous")),
        "status": req.status, "created_at": req.created_at.isoformat(), "version": req.version,
        "student": student,
    }  # fmt: skip


def list_for(session: Session, who: Principal) -> list[Request]:
    stmt = select(Request).where(Request.kind == wf.KIND)
    if who.kind == "student":
        stmt = stmt.where(Request.requester_student_id == who.id)
    elif not who.has_role(*wf.HANDLERS):
        return []
    return list(session.scalars(stmt.order_by(Request.created_at.desc()).limit(100)))
