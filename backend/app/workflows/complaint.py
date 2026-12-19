"""W2: hostel and campus complaints (electrical, plumbing, internet...).

submitted -> assigned -> in_progress -> resolved -> closed
The student confirms the fix (or reopens it); unconfirmed fixes close themselves after 72 hours.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import requests as eng
from app.engine.workflow import ASSIGNEE, REQUESTER, SYSTEM, Workflow, move, register
from app.models import Request, RequestEvent, Staff, StaffRole, Student
from app.notify import service as notify
from app.notify.service import channels_for as _channels_for
from app.security.principal import Principal

KIND = "complaint"
CATEGORIES = {  # category -> technician trade that normally handles it (None = any technician)
    "electrical": "electrician",
    "plumbing": "plumber",
    "carpentry": "carpenter",
    "cleaning": "housekeeping",
    "internet": "it",
    "mess": None,
    "safety": None,
    "transport": None,  # bus late, broken, overcrowded: goes to admin, not a technician
    "classroom": None,
    "library": None,
    "canteen": None,
    "other": None,
}
PRIORITY_OF = {"safety": "urgent", "electrical": "high"}
AUTO_CLOSE_AFTER = timedelta(hours=72)
MANAGERS = {"warden", "admin", "super_admin"}


def is_manager_of(session: Session, who: Principal, req: Request) -> bool:
    """Admins everywhere; a warden only for complaints from their own hostel."""
    if who.has_role("admin", "super_admin"):
        return True
    hostel_id = (req.payload or {}).get("hostel_id")
    return hostel_id is not None and any(
        s.role == "warden" and s.hostel_id == hostel_id for s in who.scopes
    )


def _requester(session: Session, req: Request) -> Student:
    return session.get(Student, req.requester_student_id)


def _channels(student: Student) -> tuple[str, ...]:
    # A student on a feature phone cannot open the app, so they get an SMS as well.
    return _channels_for(student)


def _on_move(session: Session, req: Request, action: str, actor: Principal) -> None:
    student = _requester(session, req)
    notify.enqueue(
        session, ("student", student.id), "request.updated",
        {"reference": req.reference, "status_key": req.status},
        channels=_channels(student), dedupe=f"{req.reference}:v{req.version}", request_id=req.id,
    )  # fmt: skip
    if action in ("assign", "reassign") and req.assignee_staff_id:
        notify.enqueue(
            session, ("staff", req.assignee_staff_id), "complaint.assigned",
            {"reference": req.reference, "category": req.payload["category"],
             "place": req.payload["place"]},
            dedupe=f"{req.reference}:assigned:v{req.version}", request_id=req.id,
        )  # fmt: skip


def _on_escalate(session: Session, req: Request) -> None:
    """Tell the people who can act: the hostel's warden(s) at level 1, every admin above that."""
    stmt = select(Staff.id).join(StaffRole, StaffRole.staff_id == Staff.id)
    if req.escalation_level <= 1 and (hostel_id := req.payload.get("hostel_id")):
        stmt = stmt.where(StaffRole.role == "warden", StaffRole.hostel_id == hostel_id)
    else:
        stmt = stmt.where(StaffRole.role.in_(("admin", "super_admin")))
    for staff_id in set(session.scalars(stmt)):
        notify.enqueue(
            session, ("staff", staff_id), "request.escalated", {"reference": req.reference},
            dedupe=f"{req.reference}:esc{req.escalation_level}:{staff_id}", request_id=req.id,
        )  # fmt: skip


WORKFLOW = register(
    Workflow(
        kind=KIND,
        prefix="CMP",
        initial="submitted",
        terminal=frozenset({"closed", "rejected", "withdrawn"}),
        transitions=(
            move(
                "assign", {"submitted", "reopened"}, "assigned", MANAGERS, guard=is_manager_of
            ),  # fmt: skip
            move(
                "reassign", {"assigned", "in_progress"}, "assigned", MANAGERS, guard=is_manager_of
            ),  # fmt: skip
            move("reject", "submitted", "rejected", MANAGERS, guard=is_manager_of, needs_note=True),
            move("withdraw", {"submitted", "assigned"}, "withdrawn", {REQUESTER}),
            move("start", "assigned", "in_progress", {ASSIGNEE}),
            move("resolve", "in_progress", "resolved", {ASSIGNEE}, needs_note=True),
            move("confirm", "resolved", "closed", {REQUESTER}),
            move("reopen", "resolved", "reopened", {REQUESTER}, needs_note=True),
            move("auto_close", "resolved", "closed", {SYSTEM}),
        ),
        sla_hours={"submitted": 4, "assigned": 24, "in_progress": 72, "reopened": 4},
        escalation_hours=12,
        max_escalation=3,
        on_move=_on_move,
        on_escalate=_on_escalate,
    )  # fmt: skip
)


def auto_close_stale(session: Session, *, now: datetime | None = None) -> int:
    """Close complaints the student never confirmed or reopened. Called by the worker."""
    now = now or datetime.now(UTC)
    # Judge by the LATEST resolve, so a complaint resolved again after a reopen gets a full 72h.
    last_resolved = (
        select(RequestEvent.request_id, func.max(RequestEvent.at).label("at"))
        .where(RequestEvent.action == "resolve")
        .group_by(RequestEvent.request_id)
        .subquery()
    )
    stale = session.scalars(
        select(Request)
        .join(last_resolved, last_resolved.c.request_id == Request.id)
        .where(
            Request.kind == KIND, Request.status == "resolved",
            last_resolved.c.at <= now - AUTO_CLOSE_AFTER,
        )
        .with_for_update(of=Request, skip_locked=True)
    ).all()  # fmt: skip
    for req in stale:
        eng.transition(session, req.id, "auto_close", eng.SYSTEM_ACTOR, note="no reply in 72h",
                       now=now)  # fmt: skip
    return len(stale)
