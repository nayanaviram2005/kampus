"""Create requests, move them through their workflow, and escalate the overdue ones.

Everything here runs inside the caller's transaction and never commits: the status change, its
timeline entry and its audit entry succeed or fail together.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session, object_session

from app.engine import audit
from app.engine.workflow import ASSIGNEE, REQUESTER, Workflow, get
from app.models import PRIORITIES, Request, RequestEvent
from app.security.principal import Principal

SYSTEM_ACTOR = Principal("system", 0, "SYSTEM")


class EngineError(Exception):
    """Base for refusals the API turns into 4xx answers."""


class NotAllowed(EngineError):
    pass


class BadTransition(EngineError):
    pass


class Conflict(EngineError):
    """Someone else changed the request first (stale version)."""


def _now() -> datetime:
    return datetime.now(UTC)


def _deadline(wf: Workflow, status: str, now: datetime, req: Request) -> datetime | None:
    if status in wf.deadline_for:  # a deadline that depends on this request (e.g. return time)
        return wf.deadline_for[status](req)
    hours = wf.sla_hours.get(status)
    if hours is None:
        return None
    session = object_session(req)
    if wf.office_days and session is not None:
        from app.engine.calendar import add_office_hours

        return add_office_hours(session, now, hours)
    return now + timedelta(hours=hours)


def _event(
    session: Session, req: Request, actor: Principal, action: str, from_status: str | None,
    note: str | None, now: datetime,
) -> None:  # fmt: skip
    session.add(
        RequestEvent(
            request_id=req.id, at=now, action=action, from_status=from_status,
            to_status=req.status, actor_kind=actor.kind, actor_key=actor.key, note=note,
        )
    )  # fmt: skip
    audit.record(
        session, actor_kind=actor.kind, actor_key=actor.key, action=f"request.{action}",
        object_type="request", object_id=req.reference,
        detail={"from": from_status, "to": req.status, "note": note}, at=now,
    )  # fmt: skip


def create_request(
    session: Session, *, kind: str, requester_student_id: int, actor: Principal,
    payload: dict | None = None, priority: str = "normal", initial: str | None = None,
    now: datetime | None = None,
) -> Request:  # fmt: skip
    wf = get(kind)
    if priority not in PRIORITIES:
        raise EngineError(f"unknown priority '{priority}'")
    start = initial or wf.initial
    if start not in wf.starts:
        raise EngineError(f"a {kind} cannot start as '{start}'")
    now = now or _now()
    seq = session.scalar(text("SELECT nextval('request_reference_seq')"))
    req = Request(
        reference=f"{wf.prefix}-{now.year}-{seq:06d}", kind=kind, status=start,
        priority=priority, requester_student_id=requester_student_id, payload=payload or {},
    )  # fmt: skip
    req.sla_due_at = _deadline(wf, start, now, req)
    session.add(req)
    session.flush()
    _event(session, req, actor, "created", None, None, now)
    return req


def _may(session: Session, actor: Principal, req: Request, allowed: frozenset[str]) -> bool:
    if actor.kind in ("system", "guardian"):  # not staff or students: only their own pseudo-role
        return actor.kind in allowed
    if REQUESTER in allowed and actor.kind == "student" and actor.id == req.requester_student_id:
        return True
    if ASSIGNEE in allowed and actor.kind == "staff" and actor.id == req.assignee_staff_id:
        return True
    return actor.has_role(*allowed)


def available_actions(session: Session, actor: Principal, req: Request) -> list[str]:
    """What this actor could do right now; the UI shows exactly these buttons."""
    return [
        t.action
        for t in get(req.kind).actions_from(req.status)
        if _may(session, actor, req, t.allowed)
        and (t.guard is None or t.guard(session, actor, req))
    ]


def transition(
    session: Session, request_id: int, action: str, actor: Principal, *, note: str | None = None,
    assignee_staff_id: int | None = None, expected_version: int | None = None,
    now: datetime | None = None,
) -> Request:  # fmt: skip
    # Lock the row so two people acting at once are handled one after the other.
    req = session.scalars(select(Request).where(Request.id == request_id).with_for_update()).one()
    wf = get(req.kind)
    if expected_version is not None and req.version != expected_version:
        raise Conflict("this request changed since you opened it; reload and try again")

    t = wf.find(action, req.status)
    if t is None:
        raise BadTransition(f"'{action}' is not possible while the request is '{req.status}'")
    if not _may(session, actor, req, t.allowed) or (
        t.guard is not None and not t.guard(session, actor, req)
    ):
        raise NotAllowed(f"you may not '{action}' this request")
    if t.needs_note and not (note and note.strip()):
        raise EngineError(f"'{action}' needs a reason")

    now = now or _now()
    old = req.status
    req.status = t.target
    if assignee_staff_id is not None:
        req.assignee_staff_id = assignee_staff_id
    req.version += 1
    if t.target in wf.terminal:
        req.closed_at, req.sla_due_at = now, None
    else:
        req.sla_due_at = _deadline(wf, t.target, now, req)
        req.sla_breached_at = None  # a fresh state starts a fresh clock
    _event(session, req, actor, action, old, note, now)
    session.flush()
    if wf.on_move:
        wf.on_move(session, req, action, actor)
    return req


def escalate_overdue(session: Session, *, now: datetime | None = None, limit: int = 200) -> int:
    """Raise every open request past its deadline one level. Safe to run from several workers
    and safe to run twice: each request is claimed with SKIP LOCKED and its deadline is pushed
    forward, so it is not picked up again until the next window passes. Returns how many."""
    now = now or _now()
    due = session.scalars(
        select(Request)
        .where(Request.closed_at.is_(None), Request.sla_due_at <= now)
        .order_by(Request.sla_due_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    for req in due:
        wf = get(req.kind)
        old = req.status
        req.sla_breached_at = req.sla_breached_at or now
        if req.escalation_level < wf.max_escalation:
            req.escalation_level += 1
            req.sla_due_at = now + timedelta(hours=wf.escalation_hours)
            action = "escalated"
        else:
            req.sla_due_at = None  # top of the ladder: stop re-escalating, keep it flagged
            action = "overdue_unresolved"
        req.version += 1
        _event(session, req, SYSTEM_ACTOR, action, old, f"level {req.escalation_level}", now)
        if wf.on_escalate and action == "escalated":
            wf.on_escalate(session, req)
    session.flush()
    return len(due)
