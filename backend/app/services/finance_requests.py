"""Money requests (refunds, concessions, waivers, instalments, disputes) on the shared engine."""

from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.engine import requests as eng
from app.models import Request, Student, StudentDue
from app.notify import service as notify
from app.security.principal import Principal
from app.workflows import finance as wf

OPEN = ("submitted", "in_review", "needs_info", "approved")


class FinanceError(eng.EngineError):
    pass


def create(
    session: Session, who: Principal, *, ftype: str, reason: str, amount: int | None = None,
    due_id: int | None = None, txn_ref: str | None = None, now: datetime | None = None,
) -> Request:  # fmt: skip
    if who.kind != "student":
        raise eng.NotAllowed("only students make these requests")
    if ftype not in wf.TYPES:
        raise FinanceError(f"type must be one of {sorted(wf.TYPES)}")
    reason = (reason or "").strip()
    if not 5 <= len(reason) <= 500:
        raise FinanceError("explain the request in 5 to 500 characters")
    _, needs_amount, _ = wf.TYPES[ftype]
    if needs_amount and (not isinstance(amount, int) or amount <= 0):
        raise FinanceError("enter the amount in whole rupees")
    if ftype in ("concession", "fine_waiver") and due_id is None:
        raise FinanceError("choose which fee this is about")
    if due_id is not None:
        due = session.get(StudentDue, due_id)
        if due is None or due.student_id != who.id:
            raise FinanceError("that fee is not due from you")
        if ftype in ("concession", "fine_waiver") and amount > due.amount_due - due.amount_paid:
            raise FinanceError("the amount is more than the balance on that fee")
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": who.id * 1000 + len(ftype)})
    clash = session.scalars(
        select(Request).where(
            Request.kind == wf.KIND, Request.requester_student_id == who.id,
            Request.payload["type"].astext == ftype, Request.status.in_(OPEN),
            Request.payload["due_id"].astext == (str(due_id) if due_id is not None else "None"),
        )
    ).first() if due_id is not None else session.scalars(
        select(Request).where(
            Request.kind == wf.KIND, Request.requester_student_id == who.id,
            Request.payload["type"].astext == ftype, Request.status.in_(OPEN),
        )
    ).first()  # fmt: skip
    if clash:
        raise FinanceError(f"you already have this request open ({clash.reference})")
    req = eng.create_request(
        session, kind=wf.KIND, requester_student_id=who.id, actor=who, now=now,
        payload={"type": ftype, "reason": reason, "amount": amount, "due_id": due_id,
                 "txn_ref": (txn_ref or "").strip() or None},
    )  # fmt: skip
    notify.enqueue(
        session, ("student", who.id), "request.created", {"reference": req.reference},
        dedupe=f"{req.reference}:created", request_id=req.id,
    )  # fmt: skip
    return req


def provide_info(session: Session, who: Principal, req: Request, text_: str) -> Request:
    req.payload = {**req.payload, "answers": [*req.payload.get("answers", []), text_.strip()]}
    return eng.transition(session, req.id, "provide_info", who, note=text_)


def can_view(session: Session, who: Principal, req: Request) -> bool:
    if who.kind == "student":
        return who.id == req.requester_student_id
    return who.has_role("accounts", "admin", "super_admin", "principal")


def list_for(
    session: Session, who: Principal, *, status: str | None = None, limit: int = 50, offset: int = 0
) -> list[Request]:
    stmt = select(Request).where(Request.kind == wf.KIND)
    if who.kind == "student":
        stmt = stmt.where(Request.requester_student_id == who.id)
    elif not who.has_role("accounts", "admin", "super_admin", "principal"):
        return []
    if status:
        stmt = stmt.where(Request.status == status)
    return list(
        session.scalars(stmt.order_by(Request.created_at.desc(), Request.id.desc())
                        .limit(limit).offset(offset))
    )  # fmt: skip


def student_of(session: Session, req: Request) -> Student:
    return session.get(Student, req.requester_student_id)
