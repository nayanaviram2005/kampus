"""W1: gate passes.

day-out / emergency:        awaiting_warden -> approved -> out -> returned
night-out / home-leave:     awaiting_guardian -> awaiting_warden -> approved -> out -> returned
The guard's scan of the signed QR makes the approved->out and out->returned moves.
"""

from datetime import UTC, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.workflow import GUARDIAN, REQUESTER, SYSTEM, Workflow, move, register
from app.models import Guardian, Request, StaffRole, Student
from app.notify import service as notify
from app.notify.service import channels_for as _channels_for
from app.security.principal import Principal
from app.workflows.complaint import MANAGERS, is_manager_of

KIND = "gatepass"
IST = timezone(timedelta(hours=5, minutes=30), "IST")  # India has no daylight saving

# type -> (needs guardian consent, longest allowed stay out)
PASS_TYPES = {
    "day_out": (False, timedelta(hours=12)),
    "night_out": (True, timedelta(days=2)),
    "home_leave": (True, timedelta(days=30)),
    "emergency": (False, timedelta(days=3)),
    # day scholars: leaving class early, or staying on campus late (lab, project, event)
    "early_leave": (False, timedelta(hours=8)),
    "late_stay": (False, timedelta(hours=8)),
}
CAMPUS_TYPES = {"early_leave", "late_stay"}  # decided by proctor / HoD / admin, not a warden
DECIDERS = MANAGERS | {"proctor", "hod"}
EARLY_GRACE = timedelta(minutes=15)  # may leave this long before the written start
RETURN_GRACE = timedelta(minutes=30)  # late return is flagged after this
SCAN_DEBOUNCE = timedelta(seconds=60)  # a double scan must not read as "left and came back"
GUARDIAN_LINK_HOURS = 24


def when(req: Request, field: str) -> datetime:
    return datetime.fromisoformat(req.payload[field])


def fmt_window(req: Request) -> str:
    a, b = when(req, "from_at").astimezone(IST), when(req, "to_at").astimezone(IST)
    return f"{a:%d %b %H:%M} to {b:%d %b %H:%M}"


def _student_name(session: Session, req: Request) -> str:
    return session.get(Student, req.requester_student_id).full_name


def can_decide(session: Session, who: Principal, req: Request) -> bool:
    """Hostel passes: that hostel's warden. Campus passes: the student's own proctor or HoD."""
    if who.has_role("admin", "super_admin"):
        return True
    if not req.payload.get("campus"):
        return is_manager_of(session, who, req)
    student = session.get(Student, req.requester_student_id)
    if who.has_role("proctor") and student.proctor_id == who.id:
        return True
    dept = student.branch.department_id
    return any(s.role == "hod" and s.department_id == dept for s in who.scopes)


def _wardens(session: Session, req: Request) -> list[int]:
    if req.payload.get("campus"):
        student = session.get(Student, req.requester_student_id)
        ids = set(
            session.scalars(
                select(StaffRole.staff_id).where(
                    StaffRole.role == "hod", StaffRole.department_id == student.branch.department_id
                )
            )
        )
        if student.proctor_id:
            ids.add(student.proctor_id)
        return sorted(
            ids
            or set(
                session.scalars(
                    select(StaffRole.staff_id).where(StaffRole.role.in_(("admin", "super_admin")))
                )
            )
        )
    hostel_id = req.payload.get("hostel_id")
    stmt = select(StaffRole.staff_id).where(StaffRole.role.in_(("admin", "super_admin")))
    if hostel_id is not None:
        stmt = select(StaffRole.staff_id).where(
            StaffRole.role == "warden", StaffRole.hostel_id == hostel_id
        )
    return sorted(set(session.scalars(stmt)))


def _guardian_sms(session: Session, req: Request, template: str, **params) -> None:
    gid = req.payload.get("guardian_id")
    if gid:
        notify.enqueue(
            session, ("guardian", gid), template,
            {"reference": req.reference, "student": _student_name(session, req), **params},
            channels=("sms",), dedupe=f"{req.reference}:{template}:v{req.version}",
            request_id=req.id,
        )  # fmt: skip


def _on_move(session: Session, req: Request, action: str, actor: Principal) -> None:
    student = session.get(Student, req.requester_student_id)
    channels = _channels_for(student)
    notify.enqueue(
        session, ("student", student.id), "request.updated",
        {"reference": req.reference, "status_key": req.status},
        channels=channels, dedupe=f"{req.reference}:v{req.version}", request_id=req.id,
    )  # fmt: skip
    if req.status == "awaiting_warden" and action != "created":
        _tell_wardens(session, req, student.full_name)
    now = datetime.now(UTC).astimezone(IST)
    if action == "exit" and req.payload["type"] != "day_out":
        _guardian_sms(session, req, "gatepass.left", time=f"{now:%H:%M}")
    if action in ("entry", "mark_returned") and req.payload["type"] != "day_out":
        _guardian_sms(session, req, "gatepass.back", time=f"{now:%H:%M}")


def _tell_wardens(session: Session, req: Request, name: str) -> None:
    for staff_id in _wardens(session, req):
        notify.enqueue(
            session, ("staff", staff_id), "gatepass.new",
            {"reference": req.reference, "student": name, "type_key": req.payload["type"]},
            dedupe=f"{req.reference}:warden:{staff_id}:v{req.version}", request_id=req.id,
        )  # fmt: skip


def _on_escalate(session: Session, req: Request) -> None:
    name = _student_name(session, req)
    if req.status == "out":
        _guardian_sms(session, req, "gatepass.overdue")
        recipients = _wardens(session, req)
        if req.escalation_level >= 2:
            recipients = sorted(set(recipients) | set(session.scalars(
                select(StaffRole.staff_id).where(StaffRole.role.in_(("admin", "super_admin")))
            )))  # fmt: skip
        template, params = "gatepass.overdue", {"reference": req.reference, "student": name}
    else:
        recipients = _wardens(session, req)
        template, params = "request.escalated", {"reference": req.reference}
    for staff_id in recipients:
        notify.enqueue(
            session, ("staff", staff_id), template, params,
            dedupe=f"{req.reference}:esc{req.escalation_level}:{staff_id}", request_id=req.id,
        )  # fmt: skip


WORKFLOW = register(
    Workflow(
        kind=KIND,
        prefix="GPS",
        initial="awaiting_warden",
        extra_starts=frozenset({"awaiting_guardian"}),
        terminal=frozenset({"returned", "rejected", "withdrawn", "expired"}),
        transitions=(
            move("guardian_approve", "awaiting_guardian", "awaiting_warden", {GUARDIAN}),
            move("guardian_decline", "awaiting_guardian", "rejected", {GUARDIAN}),
            move(
                "override_guardian",
                "awaiting_guardian",
                "awaiting_warden",
                DECIDERS,
                guard=can_decide,
                needs_note=True,
            ),  # fmt: skip
            move("approve", "awaiting_warden", "approved", DECIDERS, guard=can_decide),
            move(
                "reject",
                {"awaiting_guardian", "awaiting_warden"},
                "rejected",
                DECIDERS,
                guard=can_decide,
                needs_note=True,
            ),  # fmt: skip
            move(
                "withdraw",
                {"awaiting_guardian", "awaiting_warden", "approved"},
                "withdrawn",
                {REQUESTER},
            ),  # fmt: skip
            move("exit", "approved", "out", {"guard"}),
            move("entry", "out", "returned", {"guard"}),
            move(
                "mark_returned", "out", "returned", DECIDERS, guard=can_decide, needs_note=True
            ),  # fmt: skip
            move("expire", "approved", "expired", {SYSTEM}),
        ),
        sla_hours={"awaiting_guardian": 12, "awaiting_warden": 6},
        deadline_for={"out": lambda req: when(req, "to_at") + RETURN_GRACE},
        escalation_hours=2,
        max_escalation=3,
        on_move=_on_move,
        on_escalate=_on_escalate,
    )  # fmt: skip
)


def expire_unused(session: Session, *, now: datetime | None = None) -> int:
    """Approved passes whose window ended without anyone leaving. Called by the worker."""
    from app.engine import requests as eng

    now = now or datetime.now(UTC)
    count = 0
    for req in session.scalars(
        select(Request)
        .where(Request.kind == KIND, Request.status == "approved")
        .with_for_update(skip_locked=True)
    ).all():
        if when(req, "to_at") < now:
            eng.transition(session, req.id, "expire", eng.SYSTEM_ACTOR, now=now,
                           note="window ended unused")  # fmt: skip
            count += 1
    return count


def notify_guardian_ask(session: Session, req: Request, link: str, guardian: Guardian) -> None:
    notify.enqueue(
        session, ("guardian", guardian.id), "gatepass.guardian_ask",
        {"student": _student_name(session, req), "type_key": req.payload["type"],
         "destination": req.payload["destination"], "window": fmt_window(req), "link": link},
        channels=("sms",), dedupe=f"{req.reference}:ask", request_id=req.id,
    )  # fmt: skip
