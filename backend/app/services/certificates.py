"""Asking for, processing and verifying certificates."""

from datetime import date, datetime

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.engine import requests as eng
from app.models import Request, Student
from app.notify import service as notify
from app.security import qr
from app.security.principal import Principal
from app.workflows import certificate as wf

TYPE_NAMES = {
    "bonafide": "Bonafide certificate",
    "character": "Character certificate",
    "noc": "No-objection certificate",
    "no_dues": "No-dues certificate",
    "fee_structure": "Fee structure certificate",
    "bonafide_signed": "Bonafide certificate (Principal, on letterhead)",
    "study_letter": "Study letter (passport, visa, bank)",
    "conduct": "Conduct certificate",
    "internship_noc": "Internship no-objection letter",
    "transfer": "Transfer certificate",
}
OPEN = ("submitted", "in_review", "needs_info", "awaiting_signature")


class CertificateError(eng.EngineError):
    pass


def request_certificate(
    session: Session, who: Principal, *, ctype: str, purpose: str, copies: int = 1,
    now: datetime | None = None,
) -> Request:  # fmt: skip
    if who.kind != "student":
        raise eng.NotAllowed("only students request certificates")
    if ctype not in wf.TYPES:
        raise CertificateError(f"type must be one of {sorted(wf.TYPES)}")
    purpose = (purpose or "").strip()
    if not 3 <= len(purpose) <= 300:
        raise CertificateError("say what the certificate is for")
    if not 1 <= copies <= 5:
        raise CertificateError("you can ask for 1 to 5 copies")
    student = session.get(Student, who.id)
    if student.academic_status not in wf.TYPES[ctype][1]:
        raise CertificateError("this certificate is not available for your academic status")

    # One open request per type, even if two taps race: serialise on (student, type).
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": student.id * 100 + len(ctype)})
    open_one = session.scalars(
        select(Request).where(
            Request.kind == wf.KIND,
            Request.requester_student_id == student.id,
            Request.payload["type"].astext == ctype,
            Request.status.in_(OPEN),
        )
    ).first()
    if open_one:
        raise CertificateError(f"you already have this request open ({open_one.reference})")

    req = eng.create_request(
        session, kind=wf.KIND, requester_student_id=student.id, actor=who,
        payload={"type": ctype, "purpose": purpose, "copies": copies}, now=now,
    )  # fmt: skip
    notify.enqueue(
        session, ("student", student.id), "request.created", {"reference": req.reference},
        dedupe=f"{req.reference}:created", request_id=req.id,
    )  # fmt: skip
    return req


def provide_info(session: Session, who: Principal, req: Request, text_: str) -> Request:
    """The student answers a question; the answer is kept with the request."""
    answers = [*req.payload.get("answers", []), text_.strip()]
    req.payload = {**req.payload, "answers": answers}
    return eng.transition(session, req.id, "provide_info", who, note=text_)


def can_view(session: Session, who: Principal, req: Request) -> bool:
    if who.kind == "student":
        return who.id == req.requester_student_id
    if who.has_role("admin", "super_admin", "clerk", "principal", "vice_principal"):
        return True
    signer = wf.TYPES[req.payload["type"]][0]
    if signer == "accounts" and who.has_role("accounts"):
        return True
    if who.has_role("hod"):
        dept = session.get(Student, req.requester_student_id).branch.department_id
        return any(s.role == "hod" and s.department_id == dept for s in who.scopes)
    return False


def to_sign(session: Session, who: Principal) -> list[Request]:
    """Letters waiting for this person to sign."""
    rows = session.scalars(
        select(Request)
        .where(Request.kind == wf.KIND, Request.status == "awaiting_signature")
        .order_by(Request.created_at, Request.id)
    ).all()
    return [r for r in rows if wf.can_sign(session, who, r)]


def list_for(
    session: Session, who: Principal, *, status: str | None = None, limit: int = 50, offset: int = 0
) -> list[Request]:
    stmt = select(Request).where(Request.kind == wf.KIND)
    if who.kind == "student":
        stmt = stmt.where(Request.requester_student_id == who.id)
    if status:
        stmt = stmt.where(Request.status == status)
    rows = session.scalars(
        stmt.order_by(Request.created_at.desc(), Request.id.desc()).limit(limit * 3).offset(offset)
    ).all()
    visible = [r for r in rows if who.kind == "student" or can_view(session, who, r)]
    return visible[:limit]


def document(session: Session, req: Request) -> dict | None:
    """Everything a printable certificate needs. Only once issued (and while not revoked)."""
    if req.status != "issued":
        return None
    snap = req.payload["snapshot"]
    student = session.get(Student, req.requester_student_id)
    from app.ids.student import parse_registration_no
    from app.services.reference import load_reference

    ref = load_reference(session)
    sid = parse_registration_no(student.registration_no, programmes=ref.programmes,
                                colleges=ref.colleges)  # fmt: skip
    return {
        "certificate_no": req.reference,
        "title": TYPE_NAMES[req.payload["type"]],
        "student": snap["name"],
        "registration_no": snap["registration_no"],
        "programme": sid.programme.name if sid.programme else None,
        "branch": snap["branch"],
        "batch": sid.batch_label,
        "college": sid.college.name if sid.college else None,
        "purpose": req.payload["purpose"],
        "copies": req.payload["copies"],
        "issued_at": req.payload["issued_at"],
        "verify_code": req.payload["verify_code"],
        "type": req.payload["type"],
        "letterhead": wf.TYPES[req.payload["type"]][0] == "principal",
        "signed_by": req.payload.get("signed_by"),
        "signed_title": req.payload.get("signed_title"),
        "valid_until": req.payload.get("valid_until"),
    }


def verify(session: Session, token: str) -> dict:
    """Public check of a printed certificate. Says only what a verifier needs, not more."""
    try:
        reference, issued_at = qr.verify_certificate(token)
    except qr.BadToken:
        return {"valid": False, "reason": "This code is not genuine."}
    req = session.scalar(select(Request).where(Request.reference == reference))
    if req is None or req.kind != wf.KIND or "issued_at" not in req.payload:
        return {"valid": False, "reason": "No such certificate."}
    if abs(datetime.fromisoformat(req.payload["issued_at"]) - issued_at).total_seconds() > 1:
        return {"valid": False, "reason": "This code is not genuine."}
    if req.status == "revoked":
        return {"valid": False, "reason": "This certificate has been revoked.",
                "certificate_no": reference}  # fmt: skip
    snap = req.payload["snapshot"]
    reg = snap["registration_no"]
    until = req.payload.get("valid_until")
    if until and until < date.today().isoformat():
        reason = f"This certificate lapsed on {until}. Ask for a fresh one."
        return {"valid": False, "reason": reason, "certificate_no": reference}
    return {
        "valid": True,
        "valid_until": until,
        "signed_by": req.payload.get("signed_by"),
        "certificate_no": reference,
        "title": TYPE_NAMES[req.payload["type"]],
        "student": snap["name"],
        "registration_no_masked": reg[:4] + "****" + reg[-2:],
        "issued_on": req.payload["issued_at"][:10],
    }
