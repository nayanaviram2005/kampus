"""W3: certificate requests (bonafide, character, no-dues...).

submitted -> in_review -> (awaiting_signature ->) issued        needs_info loops back to in_review
An issued certificate carries a signed verification code anyone can check; an admin can revoke it.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine.workflow import REQUESTER, Workflow, move, register
from app.models import Request, Staff, StaffRole, Student
from app.notify import service as notify
from app.notify.service import channels_for as _channels_for
from app.security import qr
from app.security.principal import Principal

KIND = "certificate"
# type -> (who signs, student statuses allowed to ask)
TYPES = {
    "bonafide": ("clerk", {"active"}),
    "character": ("hod", {"active", "passed_out"}),
    "noc": ("hod", {"active"}),
    "no_dues": ("accounts", {"active", "passed_out"}),
    "fee_structure": ("accounts", {"active"}),
    # on college letterhead, signed by the Principal (or the Vice Principal while they are away)
    "bonafide_signed": ("principal", {"active"}),
    "study_letter": ("principal", {"active"}),  # passport, visa, bank, scholarship portals
    "conduct": ("principal", {"active", "passed_out"}),
    "internship_noc": ("principal", {"active"}),
    "transfer": ("principal", {"active", "passed_out"}),
}
STAFF = {"clerk", "hod", "accounts", "admin", "super_admin", "principal", "vice_principal"}
PRINCIPAL_SIGNS = {"principal", "vice_principal", "super_admin"}
NEEDS_CLEARANCE = {"no_dues", "transfer"}  # not issued while the student still owes money
VALID_DAYS = {"bonafide_signed": 90, "study_letter": 90, "internship_noc": 60}  # others never lapse


def _student(session: Session, req: Request) -> Student:
    return session.get(Student, req.requester_student_id)


def outstanding(session: Session, student_id: int) -> int:
    from app.models import SectionCharge, StudentDue

    dues = session.scalars(select(StudentDue).where(StudentDue.student_id == student_id)).all()
    owed = sum(d.amount_due - d.amount_paid for d in dues if d.amount_paid < d.amount_due)
    # charges raised by other sections (disciplinary fines, back-exam fees...) count too
    open_charges = select(func.coalesce(func.sum(SectionCharge.amount), 0)).where(
        SectionCharge.student_id == student_id, SectionCharge.status == "awaiting"
    )
    owed += session.scalar(open_charges) or 0
    return owed


def can_sign(session: Session, who: Principal, req: Request) -> bool:
    """Right role AND right scope: an HoD signs only for their own department's students, and
    no one can sign a no-dues certificate for a student who still owes money."""
    signer = TYPES[req.payload["type"]][0]
    if signer == "principal":
        ok = who.has_role(*PRINCIPAL_SIGNS)  # an admin cannot sign in the Principal's place
    elif who.has_role("admin", "super_admin"):
        ok = True
    elif signer == "hod":
        dept = _student(session, req).branch.department_id
        ok = any(s.role == "hod" and s.department_id == dept for s in who.scopes)
    else:
        ok = who.has_role(signer)
    if (
        ok
        and req.payload["type"] in NEEDS_CLEARANCE
        and outstanding(session, req.requester_student_id)
    ):
        return False
    return ok


def _clerk_signs_directly(session: Session, who: Principal, req: Request) -> bool:
    return TYPES[req.payload["type"]][0] == "clerk"


def _on_move(session: Session, req: Request, action: str, actor: Principal) -> None:
    student = _student(session, req)
    if action in ("issue", "issue_direct"):
        now = datetime.now(UTC)
        signer = session.get(Staff, actor.id)
        days = VALID_DAYS.get(req.payload["type"])
        req.payload = {
            **req.payload,
            "issued_at": now.isoformat(),
            "issued_by": actor.key,
            "signed_by": signer.full_name if signer else actor.key,
            "signed_title": signer.designation if signer else "",
            "valid_until": (now + timedelta(days=days)).date().isoformat() if days else None,
            "verify_code": qr.issue_certificate(req.reference, now),
            "snapshot": {
                "name": student.full_name, "registration_no": student.registration_no,
                "branch": student.branch.name,
            },
        }  # fmt: skip
    channels = _channels_for(student)
    notify.enqueue(
        session, ("student", student.id), "request.updated",
        {"reference": req.reference, "status_key": req.status},
        channels=channels, dedupe=f"{req.reference}:v{req.version}", request_id=req.id,
    )  # fmt: skip


def _on_escalate(session: Session, req: Request) -> None:
    roles = ("admin", "super_admin") if req.escalation_level > 1 else ("clerk", "admin")
    stmt = select(StaffRole.staff_id).where(StaffRole.role.in_(roles))
    for staff_id in sorted(set(session.scalars(stmt))):
        notify.enqueue(
            session, ("staff", staff_id), "request.escalated", {"reference": req.reference},
            dedupe=f"{req.reference}:esc{req.escalation_level}:{staff_id}", request_id=req.id,
        )  # fmt: skip


WORKFLOW = register(
    Workflow(
        kind=KIND,
        prefix="CRT",
        initial="submitted",
        terminal=frozenset({"rejected", "withdrawn", "revoked"}),
        transitions=(
            move("take", "submitted", "in_review", {"clerk", "admin"}),
            move(
                "request_info",
                {"in_review", "awaiting_signature"},
                "needs_info",
                STAFF,
                needs_note=True,
            ),  # fmt: skip
            move("provide_info", "needs_info", "in_review", {REQUESTER}, needs_note=True),
            move("send_for_signature", "in_review", "awaiting_signature", {"clerk", "admin"}),
            move(
                "issue_direct",
                "in_review",
                "issued",
                {"clerk", "admin", "super_admin"},
                guard=lambda s, a, r: _clerk_signs_directly(s, a, r) and can_sign(s, a, r),
            ),
            move(
                "issue",
                "awaiting_signature",
                "issued",
                {"hod", "accounts", "admin", "super_admin", "principal", "vice_principal"},
                guard=can_sign,
            ),  # fmt: skip
            move(
                "reject",
                {"submitted", "in_review", "awaiting_signature"},
                "rejected",
                STAFF,
                needs_note=True,
            ),  # fmt: skip
            move(
                "withdraw",
                {"submitted", "in_review", "needs_info", "awaiting_signature"},
                "withdrawn",
                {REQUESTER},
            ),  # fmt: skip
            move("revoke", "issued", "revoked", {"admin", "super_admin"}, needs_note=True),
        ),
        office_days=True,
        sla_hours={"submitted": 24, "in_review": 48, "awaiting_signature": 48, "needs_info": 168},
        escalation_hours=24,
        max_escalation=2,
        on_move=_on_move,
        on_escalate=_on_escalate,
    )  # fmt: skip
)
