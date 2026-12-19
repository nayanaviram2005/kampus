"""Privacy: what the student agreed to, a copy of their own data, who looked at their record,
and how long we keep things."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import (
    AccessLog,
    ConsentRecord,
    ForumPost,
    IdempotencyKey,
    Notification,
    Payment,
    Request,
    SmsMessage,
    Staff,
    StaffRole,
    Student,
    Visitor,
)
from app.models.services import CONSENT_PURPOSES
from app.notify import service as notify
from app.security.principal import Principal

NOTICE_VERSION = "1.0"
PURPOSE_TEXT = {
    "sms_updates": "Send me text messages about my requests, fees and bus delays.",
    "guardian_contact": "Contact my guardian about gate passes and emergencies.",
    "photo_storage": "Keep the photos I attach to complaints.",
    "forum_identity": "Let moderators see my name behind anonymous forum posts.",
}
# Without these the service cannot work safely, so they cannot be withdrawn here.
REQUIRED = {"forum_identity"}
KEEP = {  # how long each kind of record is kept
    "read_notifications_days": 180,
    "sms_days": 90,
    "idempotency_days": 14,
    "visitor_days": 365,
    "access_log_days": 730,
}


class PrivacyError(eng.EngineError):
    pass


def current_consents(session: Session, student_id: int) -> dict[str, bool]:
    out: dict[str, bool] = {}
    for r in session.scalars(
        select(ConsentRecord)
        .where(ConsentRecord.student_id == student_id)
        .order_by(ConsentRecord.id)
    ):
        out[r.purpose] = r.granted
    return out


def privacy_view(session: Session, who: Principal) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    have = current_consents(session, who.id)
    return {
        "notice_version": NOTICE_VERSION,
        "purposes": [
            {"purpose": p, "text": PURPOSE_TEXT[p], "granted": have.get(p, True),
             "required": p in REQUIRED, "answered": p in have}
            for p in CONSENT_PURPOSES
        ],
    }  # fmt: skip


def set_consent(session: Session, who: Principal, purpose: str, granted: bool) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    if purpose not in CONSENT_PURPOSES:
        raise PrivacyError("unknown purpose")
    if purpose in REQUIRED and not granted:
        raise PrivacyError(
            "this one is needed for the forum to be moderated; do not post anonymously instead"
        )
    session.add(
        ConsentRecord(student_id=who.id, purpose=purpose, granted=granted,
                      notice_version=NOTICE_VERSION, at=datetime.now(UTC))
    )  # fmt: skip
    session.flush()
    return privacy_view(session, who)


def may_sms(session: Session, student_id: int) -> bool:
    """SMS goes out unless the student said no. Safety messages ignore this."""
    return current_consents(session, student_id).get("sms_updates", True)


def export_my_data(session: Session, who: Principal) -> dict:
    """Everything we hold about the student, in one file they can keep. Logged."""
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    s = session.get(Student, who.id)
    audit.record(session, actor_kind="student", actor_key=who.key, action="privacy.export",
                 object_type="student", object_id=s.id)  # fmt: skip
    reqs = session.scalars(
        select(Request).where(Request.requester_student_id == s.id).order_by(Request.id)
    ).all()
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "profile": {
            "registration_no": s.registration_no,
            "name": s.full_name,
            "mobile": s.mobile,
            "gender": s.gender,
            "residence": s.residence_type,
            "branch": s.branch.name,
            "language": s.preferred_language,
        },
        "consents": current_consents(session, s.id),
        "requests": [
            {
                "reference": r.reference,
                "kind": r.kind,
                "status": r.status,
                "created_at": r.created_at.isoformat(),
                "details": {k: v for k, v in r.payload.items() if k not in ("guardian_token_hash",)}
                if r.kind != "grievance"
                else "kept private; ask the grievance officer",
            }
            for r in reqs
        ],  # fmt: skip
        "payments": [
            {
                "receipt_no": p.receipt_no,
                "amount": p.amount,
                "mode": p.mode,
                "paid_at": p.paid_at.isoformat(),
                "status": p.status,
            }
            for p in session.scalars(select(Payment).where(Payment.student_id == s.id))
        ],  # fmt: skip
        "forum_posts": [
            {"id": p.id, "title": p.title, "anonymous": p.anonymous, "votes": p.votes}
            for p in session.scalars(select(ForumPost).where(ForumPost.author_student_id == s.id))
        ],  # fmt: skip
        "visitors": [
            {"name": v.name, "in_at": v.in_at.isoformat() if v.in_at else None}
            for v in session.scalars(select(Visitor).where(Visitor.host_student_id == s.id))
        ],  # fmt: skip
        "who_viewed_my_record": who_viewed(session, who),
    }


def data_request(session: Session, who: Principal, what: str, note: str | None) -> dict:
    """Ask for correction or erasure. Records and tells the administration; things the college
    must keep (fee receipts, certificates) are kept, the rest is dealt with by a person."""
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    if what not in ("corrected", "erased"):
        raise PrivacyError("what must be corrected or erased")
    s = session.get(Student, who.id)
    entry = audit.record(
        session, actor_kind="student", actor_key=who.key, action=f"privacy.{what}",
        object_type="student", object_id=s.id, detail={"note": (note or "")[:300]},
    )  # fmt: skip
    ref = f"DPR-{entry.id:06d}"
    for sid in sorted(set(session.scalars(select(StaffRole.staff_id).where(
            StaffRole.role.in_(("super_admin", "admin")))))):  # fmt: skip
        notify.enqueue(session, ("staff", sid), "privacy.request",
                       {"student": s.full_name, "what": what, "reference": ref},
                       dedupe=f"{ref}:{sid}")  # fmt: skip
    return {"reference": ref, "message": "The administration will answer within 30 days. "
            "Fee receipts and issued certificates have to be kept by law."}  # fmt: skip


# ------------------------------------------------------------ access log


def log_access(session: Session, who: Principal, student: Student, what: str) -> None:
    """Remember that a staff member opened this student's restricted record."""
    if who.kind != "staff" or who.id is None:
        return
    session.add(
        AccessLog(at=datetime.now(UTC), staff_id=who.id, student_id=student.id, what=what[:40])
    )


def who_viewed(session: Session, who: Principal, limit: int = 50) -> list[dict]:
    rows = session.execute(
        select(AccessLog, Staff.full_name, Staff.designation)
        .join(Staff, Staff.id == AccessLog.staff_id)
        .where(AccessLog.student_id == who.id)
        .order_by(AccessLog.id.desc())
        .limit(limit)
    ).all()
    return [{"at": a.at.isoformat(), "who": n, "role": d, "what": a.what} for a, n, d in rows]


def access_report(
    session: Session, who: Principal, registration_no: str | None = None
) -> list[dict]:
    if not who.has_role("admin", "super_admin", "principal"):
        raise eng.NotAllowed("not allowed")
    stmt = (
        select(AccessLog, Staff.full_name, Student.registration_no)
        .join(Staff, Staff.id == AccessLog.staff_id)
        .join(Student, Student.id == AccessLog.student_id)
        .order_by(AccessLog.id.desc())
        .limit(200)
    )
    if registration_no:
        stmt = stmt.where(Student.registration_no == registration_no)
    return [
        {"at": a.at.isoformat(), "staff": n, "student": reg, "what": a.what}
        for a, n, reg in session.execute(stmt).all()
    ]


# ------------------------------------------------------------ retention


def purge(session: Session, now: datetime | None = None) -> dict[str, int]:
    """Delete what the college has no reason to keep. Receipts, certificates, the audit chain and
    request history are never touched here."""
    now = now or datetime.now(UTC)
    n = {}
    n["notifications"] = session.execute(
        delete(Notification).where(
            Notification.read_at.is_not(None),
            Notification.read_at < now - timedelta(days=KEEP["read_notifications_days"]),
        )
    ).rowcount  # fmt: skip
    n["sms"] = session.execute(
        delete(SmsMessage).where(SmsMessage.at < now - timedelta(days=KEEP["sms_days"]))
    ).rowcount  # fmt: skip
    n["idempotency_keys"] = session.execute(
        delete(IdempotencyKey).where(
            IdempotencyKey.created_at < now - timedelta(days=KEEP["idempotency_days"])
        )
    ).rowcount  # fmt: skip
    n["visitors"] = session.execute(
        delete(Visitor).where(Visitor.created_at < now - timedelta(days=KEEP["visitor_days"]))
    ).rowcount  # fmt: skip
    n["access_log"] = session.execute(
        delete(AccessLog).where(AccessLog.at < now - timedelta(days=KEEP["access_log_days"]))
    ).rowcount  # fmt: skip
    audit.record(session, actor_kind="system", actor_key="retention", action="retention.purge",
                 object_type="system", object_id="retention", detail=n, at=now)  # fmt: skip
    return n


def total_logged(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(AccessLog)) or 0
