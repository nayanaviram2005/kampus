"""W5: private reports (harassment, ragging, discrimination, a staff member's conduct).

A separate route on purpose: it never appears on the forum, wardens and the admin office cannot
open it, and the student may stay anonymous to the officer. Only the grievance officer and the
Principal can see these.
submitted -> in_review -> resolved | dismissed        needs_info loops back to in_review
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.workflow import REQUESTER, Workflow, move, register
from app.models import Request, StaffRole, Student
from app.notify import service as notify
from app.notify.service import channels_for as _channels_for
from app.security.principal import Principal

KIND = "grievance"
TYPES = {
    "harassment": "Harassment",
    "ragging": "Ragging",
    "discrimination": "Discrimination",
    "staff_conduct": "Conduct of a staff member",
    "other": "Something else",
}
HANDLERS = {"grievance", "principal"}


def _on_move(session: Session, req: Request, action: str, actor: Principal) -> None:
    student = session.get(Student, req.requester_student_id)
    notify.enqueue(
        session, ("student", student.id), "grievance.update",
        {"reference": req.reference, "status_key": req.status},
        channels=_channels_for(student),
        dedupe=f"{req.reference}:v{req.version}", request_id=req.id,
    )  # fmt: skip


def _on_escalate(session: Session, req: Request) -> None:
    ids = set(session.scalars(select(StaffRole.staff_id).where(StaffRole.role.in_(HANDLERS))))
    for staff_id in sorted(ids):
        notify.enqueue(
            session, ("staff", staff_id), "request.escalated", {"reference": req.reference},
            dedupe=f"{req.reference}:esc{req.escalation_level}:{staff_id}", request_id=req.id,
        )  # fmt: skip


WORKFLOW = register(
    Workflow(
        kind=KIND,
        prefix="GRV",
        initial="submitted",
        terminal=frozenset({"resolved", "dismissed", "withdrawn"}),
        transitions=(
            move("take", "submitted", "in_review", HANDLERS),
            move("request_info", {"in_review"}, "needs_info", HANDLERS, needs_note=True),
            move("provide_info", "needs_info", "in_review", {REQUESTER}, needs_note=True),
            move("resolve", "in_review", "resolved", HANDLERS, needs_note=True),
            move("dismiss", {"submitted", "in_review"}, "dismissed", HANDLERS, needs_note=True),
            move("withdraw", {"submitted", "in_review", "needs_info"}, "withdrawn", {REQUESTER}),
        ),
        sla_hours={"submitted": 24, "in_review": 120, "needs_info": 240},
        escalation_hours=24,
        max_escalation=2,
        on_move=_on_move,
        on_escalate=_on_escalate,
    )  # fmt: skip
)
