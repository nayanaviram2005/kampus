"""W4: money requests that need a person's decision.

submitted -> in_review -> approved -> settled          needs_info loops back to in_review
A payment dispute is closed straight from in_review with `resolve`. Concessions and fine waivers
are decided by the principal's office (admin / principal), never by the accounts clerk who would
also be the one collecting the money: nobody approves their own work.
"""

from sqlalchemy.orm import Session

from app.engine.workflow import REQUESTER, Workflow, move, register
from app.models import Request, Student, StudentDue
from app.notify import service as notify
from app.notify.service import channels_for as _channels_for
from app.security.principal import Principal

KIND = "finance"
# type -> (label, needs an amount, decided by the principal's office instead of accounts)
TYPES = {
    "refund_caution": ("Caution deposit refund", False, False),
    "refund_mess": ("Mess advance refund", True, False),
    "concession": ("Fee concession", True, True),
    "fine_waiver": ("Late-fine waiver", True, True),
    "instalment": ("Instalment plan", True, False),
    "payment_dispute": ("Payment dispute", False, False),
}
TOP = {"admin", "super_admin", "principal"}


def _principal_office(req: Request) -> bool:
    return TYPES[req.payload["type"]][2]


def can_approve(session: Session, who: Principal, req: Request) -> bool:
    if _principal_office(req):
        return who.has_role(*TOP)
    return who.has_role("accounts", *TOP)


def _on_move(session: Session, req: Request, action: str, actor: Principal) -> None:
    student = session.get(Student, req.requester_student_id)
    if action == "settle":
        due_id, amount = req.payload.get("due_id"), int(req.payload.get("amount") or 0)
        if req.payload["type"] in ("concession", "fine_waiver") and due_id and amount > 0:
            due = session.get(StudentDue, due_id)
            if due and due.student_id == student.id:
                # never below what has already been paid
                due.amount_due = max(due.amount_paid, due.amount_due - amount)
    channels = _channels_for(student)
    notify.enqueue(
        session, ("student", student.id), "finance.update",
        {"reference": req.reference, "status_key": req.status},
        channels=channels, dedupe=f"{req.reference}:v{req.version}", request_id=req.id,
    )  # fmt: skip


WORKFLOW = register(
    Workflow(
        kind=KIND,
        prefix="FIN",
        initial="submitted",
        terminal=frozenset({"settled", "rejected", "withdrawn"}),
        transitions=(
            move("take", "submitted", "in_review", {"accounts", "admin", "super_admin"}),
            move(
                "request_info",
                {"in_review", "approved"},
                "needs_info",
                {"accounts", *TOP},
                needs_note=True,
            ),  # fmt: skip
            move("provide_info", "needs_info", "in_review", {REQUESTER}, needs_note=True),
            move(
                "approve",
                "in_review",
                "approved",
                {"accounts", *TOP},
                guard=can_approve,
                needs_note=False,
            ),  # fmt: skip
            move("settle", "approved", "settled", {"accounts", "admin", "super_admin"}),
            move(
                "resolve",
                "in_review",
                "settled",
                {"accounts", "admin", "super_admin"},
                guard=lambda s, a, r: r.payload["type"] == "payment_dispute",
                needs_note=True,
            ),  # fmt: skip
            move(
                "reject",
                {"submitted", "in_review", "approved"},
                "rejected",
                {"accounts", *TOP},
                needs_note=True,
            ),  # fmt: skip
            move("withdraw", {"submitted", "in_review", "needs_info"}, "withdrawn", {REQUESTER}),
        ),
        office_days=True,
        sla_hours={"submitted": 24, "in_review": 72, "approved": 72, "needs_info": 168},
        escalation_hours=24,
        max_escalation=2,
        on_move=_on_move,
    )  # fmt: skip
)
