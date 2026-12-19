# ruff: noqa: E501
"""W6: leave from classes (medical, personal, duty).

submitted -> approved | rejected | withdrawn. Approved leave shows as L in attendance for every
day it covers, including classes already marked absent. Decided by the student's proctor, their
HoD, or the administration.
"""

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.workflow import REQUESTER, Workflow, move, register
from app.models import (
    AttendanceMark,
    ClassSession,
    LeaveApplication,
    Request,
    Staff,
    StaffRole,
    Student,
    Teaching,
)
from app.notify import service as notify
from app.security.principal import Principal

KIND = "leave"
TYPES = {
    "medical": "Medical leave",
    "personal": "Personal leave",
    "duty": "Duty leave (event, sports)",
}
DECIDERS = {"proctor", "hod", "admin", "super_admin"}
MAX_DAYS = 30


def days_of(req: Request) -> list[date]:
    a, b = date.fromisoformat(req.payload["from_day"]), date.fromisoformat(req.payload["to_day"])
    return [a + timedelta(days=i) for i in range((b - a).days + 1)]


def can_decide(session: Session, who: Principal, req: Request) -> bool:
    if who.kind != "staff":
        return False
    if who.has_role("admin", "super_admin"):
        return True
    stu = session.get(Student, req.requester_student_id)
    if who.has_role("proctor") and stu.proctor_id == who.id:
        return True
    return any(s.role == "hod" and s.department_id == stu.branch.department_id for s in who.scopes)


def _apply(session: Session, req: Request) -> None:
    """Record the leave days and turn absences inside them into leave."""
    days = days_of(req)
    for d in days:
        if session.get(LeaveApplication, (req.requester_student_id, d)) is None:
            session.add(
                LeaveApplication(student_id=req.requester_student_id, day=d, request_id=req.id)
            )
    session.flush()
    stu = session.get(Student, req.requester_student_id)
    marks = session.scalars(
        select(AttendanceMark)
        .join(ClassSession, ClassSession.id == AttendanceMark.session_id)
        .join(Teaching, Teaching.id == ClassSession.teaching_id)
        .where(AttendanceMark.student_id == stu.id, AttendanceMark.status == "A",
               ClassSession.day.in_(days))
    )  # fmt: skip
    for m in marks:
        m.status = "L"


def _on_move(session: Session, req: Request, action: str, actor: Principal) -> None:
    stu = session.get(Student, req.requester_student_id)
    if action == "approve":
        _apply(session, req)
    if req.status in ("approved", "rejected"):
        notify.enqueue(
            session, ("student", stu.id), "request.updated",
            {"reference": req.reference, "status_key": req.status},
            dedupe=f"{req.reference}:v{req.version}", request_id=req.id,
        )  # fmt: skip


def _on_escalate(session: Session, req: Request) -> None:
    for sid in sorted(
        set(session.scalars(select(StaffRole.staff_id).where(StaffRole.role == "admin")))
    ):
        notify.enqueue(session, ("staff", sid), "request.escalated", {"reference": req.reference},
                       dedupe=f"{req.reference}:esc{req.escalation_level}:{sid}", request_id=req.id)  # fmt: skip


WORKFLOW = register(
    Workflow(
        kind=KIND,
        prefix="LVE",
        initial="submitted",
        terminal=frozenset({"approved", "rejected", "withdrawn"}),
        transitions=(
            move("approve", "submitted", "approved", DECIDERS, guard=can_decide),
            move("reject", "submitted", "rejected", DECIDERS, guard=can_decide, needs_note=True),
            move("withdraw", "submitted", "withdrawn", {REQUESTER}),
        ),
        office_days=True,
        sla_hours={"submitted": 48},
        escalation_hours=24,
        max_escalation=1,
        on_move=_on_move,
        on_escalate=_on_escalate,
    )  # fmt: skip
)
_ = Staff
