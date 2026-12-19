"""Requesting, approving, scanning and tracking gate passes."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.engine import requests as eng
from app.models import (
    Bed,
    BedAllotment,
    Block,
    Guardian,
    Hostel,
    Request,
    Room,
    Student,
    StudentGuardian,
)  # fmt: skip
from app.notify import service as notify
from app.security import qr
from app.security.principal import Principal
from app.workflows import gatepass as wf


class PassError(eng.EngineError):
    pass


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _aware(value: datetime) -> datetime:
    """A time typed without a zone is taken to be Indian time."""
    return value.replace(tzinfo=wf.IST) if value.tzinfo is None else value


def request_pass(
    session: Session, who: Principal, *, ptype: str, from_at: datetime, to_at: datetime,
    destination: str, reason: str, now: datetime | None = None,
    filed_by: Principal | None = None,
) -> Request:  # fmt: skip
    if who.kind != "student":
        raise eng.NotAllowed("only students request gate passes")
    if ptype not in wf.PASS_TYPES:
        raise PassError(f"type must be one of {sorted(wf.PASS_TYPES)}")
    now = now or datetime.now(UTC)
    from_at, to_at = _aware(from_at).astimezone(UTC), _aware(to_at).astimezone(UTC)
    needs_guardian, longest = wf.PASS_TYPES[ptype]
    destination, reason = (destination or "").strip(), (reason or "").strip()
    if not (3 <= len(destination) <= 120 and 3 <= len(reason) <= 500):
        raise PassError("give a destination and a reason")
    if from_at < now - timedelta(minutes=5):
        raise PassError("the pass cannot start in the past")
    if to_at <= from_at:
        raise PassError("the return time must be after the start time")
    if to_at - from_at > longest:
        raise PassError(f"a {ptype.replace('_', '-')} pass can be at most {longest}")

    student = session.get(Student, who.id)
    if student.academic_status != "active":
        raise PassError("passes are not available for your current academic status")
    from app.services import discipline  # noqa: PLC0415

    if discipline.active_suspension(session, student.id):
        raise PassError("passes are not available while a suspension is in force")
    row = session.execute(
        select(Hostel.id, Hostel.name, Hostel.curfew_time)
        .select_from(BedAllotment)
        .join(Bed, Bed.id == BedAllotment.bed_id)
        .join(Room, Room.id == Bed.room_id)
        .join(Block, Block.id == Room.block_id)
        .join(Hostel, Hostel.id == Block.hostel_id)
        .where(BedAllotment.student_id == student.id, BedAllotment.to_date.is_(None))
    ).first()
    campus = ptype in wf.CAMPUS_TYPES
    if campus and row is not None:
        raise PassError("this pass is for day scholars; hostel residents use day-out")
    if row is None and not campus:
        raise PassError(
            "gate passes are for hostel residents; day scholars can ask for a campus pass"
        )
    hostel_id, hostel_name, curfew = row if row is not None else (None, None, None)

    if ptype == "day_out":
        end_local = to_at.astimezone(wf.IST)
        if end_local.date() != from_at.astimezone(wf.IST).date() or end_local.time() > curfew:
            raise PassError(f"a day-out must end the same day before curfew ({curfew:%H:%M})")

    live = session.scalars(
        select(Request).where(
            Request.kind == wf.KIND,
            Request.requester_student_id == student.id,
            Request.closed_at.is_(None),
        )
    ).all()
    for other in live:
        if wf.when(other, "from_at") < to_at and from_at < wf.when(other, "to_at"):
            raise PassError(f"this overlaps your pass {other.reference}")

    guardian = _consenting_guardian(session, student) if needs_guardian else None
    payload = {
        "type": ptype, "from_at": from_at.isoformat(), "to_at": to_at.isoformat(),
        "destination": destination, "reason": reason, "hostel_id": hostel_id,
        "hostel": hostel_name, "guardian_id": None,
    }  # fmt: skip
    if campus:
        payload["campus"] = True
    # Guardians are told about every pass that is not a plain day-out, whether or not their
    # consent is required (emergencies are reported, not asked).
    primary = _primary_guardian(session, student)
    if primary:
        payload["guardian_id"] = primary.id

    token = None
    start = "awaiting_warden"
    if needs_guardian and guardian is not None:
        start = "awaiting_guardian"
        token = secrets.token_urlsafe(24)
        payload["guardian_id"] = guardian.id
        payload["guardian_token_hash"] = _sha(token)
        payload["guardian_token_expires"] = (
            now + timedelta(hours=wf.GUARDIAN_LINK_HOURS)
        ).isoformat()
    elif needs_guardian:
        payload["guardian_unreachable"] = True  # the warden decides alone, and can see why

    if filed_by is not None:
        payload["filed_by"] = filed_by.key  # a warden filed this for the student
    req = eng.create_request(
        session, kind=wf.KIND, requester_student_id=student.id, actor=filed_by or who,
        payload=payload,
        priority="urgent" if ptype == "emergency" else "normal", initial=start, now=now,
    )  # fmt: skip
    notify.enqueue(
        session, ("student", student.id), "request.created", {"reference": req.reference},
        dedupe=f"{req.reference}:created", request_id=req.id,
    )  # fmt: skip
    if token:
        link = f"{settings.public_base_url}/g/{token}"
        wf.notify_guardian_ask(session, req, link, guardian)
    else:
        wf._tell_wardens(session, req, student.full_name)
    return req


def _primary_guardian(session: Session, student: Student) -> Guardian | None:
    return session.scalars(
        select(Guardian)
        .join(StudentGuardian)
        .where(StudentGuardian.student_id == student.id, StudentGuardian.is_primary)
    ).first()


def _consenting_guardian(session: Session, student: Student) -> Guardian | None:
    return session.scalars(
        select(Guardian)
        .join(StudentGuardian)
        .where(
            StudentGuardian.student_id == student.id,
            StudentGuardian.can_approve_gate_pass,
            StudentGuardian.may_be_contacted,
        )
        .order_by(StudentGuardian.is_primary.desc(), Guardian.id)
    ).first()


# ---------- guardian consent (no login: a one-time link) ----------


def _by_token(session: Session, token: str, now: datetime) -> Request | None:
    req = session.scalar(
        select(Request)
        .where(
            Request.kind == wf.KIND,
            Request.status == "awaiting_guardian",
            Request.payload["guardian_token_hash"].astext == _sha(token or ""),
        )
        .with_for_update()
    )
    if req is None:
        return None
    if datetime.fromisoformat(req.payload["guardian_token_expires"]) < now:
        return None
    return req


def consent_preview(session: Session, token: str, *, now: datetime | None = None) -> dict | None:
    """What the guardian sees before deciding. None for a bad, used or expired link."""
    req = _by_token(session, token, now or datetime.now(UTC))
    if req is None:
        return None
    return {
        "student": session.get(Student, req.requester_student_id).full_name,
        "type": req.payload["type"], "destination": req.payload["destination"],
        "reason": req.payload["reason"], "window": wf.fmt_window(req),
    }  # fmt: skip


def guardian_decide(
    session: Session, token: str, *, approve: bool, now: datetime | None = None
) -> Request | None:
    now = now or datetime.now(UTC)
    req = _by_token(session, token, now)
    if req is None:
        return None
    guardian = Principal("guardian", req.payload["guardian_id"], f"G{req.payload['guardian_id']}")
    # The link works once: drop the hash whatever the answer.
    req.payload = {**req.payload, "guardian_token_hash": None}
    return eng.transition(
        session, req.id, "guardian_approve" if approve else "guardian_decline", guardian,
        note="decided through the SMS link", now=now,
    )  # fmt: skip


# ---------- QR and scanning ----------


def qr_token(req: Request) -> str | None:
    """Only while the pass can still be used, and only ever handed to the student who owns it."""
    if req.status not in ("approved", "out"):
        return None
    start = wf.when(req, "from_at") - wf.EARLY_GRACE
    return qr.issue(req.reference, start, wf.when(req, "to_at") + wf.RETURN_GRACE)


def scan(session: Session, guard: Principal, token: str, *, now: datetime | None = None) -> dict:
    """The guard scans a QR. Valid scans move the pass (leaving, then returning)."""
    now = now or datetime.now(UTC)
    if not guard.has_role("guard"):
        raise eng.NotAllowed("only gate guards scan passes")
    try:
        parsed = qr.verify(token)
    except qr.BadToken as exc:
        return {"ok": False, "verdict": "invalid", "message": str(exc)}

    req = session.scalar(
        select(Request).where(Request.reference == parsed.reference, Request.kind == wf.KIND)
        .with_for_update()
    )  # fmt: skip
    if req is None:
        return {"ok": False, "verdict": "invalid", "message": "no such pass"}

    student = session.get(Student, req.requester_student_id)
    info = {
        "student": student.full_name, "photo_url": student.photo_url,
        "hostel": req.payload["hostel"],
        "type": req.payload["type"], "destination": req.payload["destination"],
        "window": wf.fmt_window(req), "reference": req.reference,
    }  # fmt: skip
    gate = next((s.gate_id for s in guard.scopes if s.role == "guard"), None)
    note = f"gate:{gate}"

    last_scan = _last_scan(session, req)
    if last_scan and now - last_scan.at < wf.SCAN_DEBOUNCE:
        return {"ok": True, "verdict": "just_scanned", "direction": last_scan.action, **info,
                "message": "already scanned a moment ago"}  # fmt: skip

    if req.status == "approved":
        if now < wf.when(req, "from_at") - wf.EARLY_GRACE:
            return {"ok": False, "verdict": "too_early", **info, "message": "pass not valid yet"}
        if now > wf.when(req, "to_at"):
            return {"ok": False, "verdict": "expired", **info, "message": "pass has expired"}
        eng.transition(session, req.id, "exit", guard, note=note, now=now)
        return {"ok": True, "verdict": "exit_ok", **info, "message": "allowed out"}
    if req.status == "out":
        late = now > wf.when(req, "to_at") + wf.RETURN_GRACE
        eng.transition(
            session, req.id, "entry", guard, note=note + (" late" if late else ""), now=now
        )
        return {"ok": True, "verdict": "entry_late" if late else "entry_ok", **info,
                "message": "back on campus" + (" (late)" if late else "")}  # fmt: skip
    return {"ok": False, "verdict": "not_valid", "status": req.status, **info,
            "message": f"this pass is {req.status.replace('_', ' ')}"}  # fmt: skip


def _last_scan(session: Session, req: Request):
    from app.models import RequestEvent

    return session.scalars(
        select(RequestEvent)
        .where(RequestEvent.request_id == req.id, RequestEvent.action.in_(("exit", "entry")))
        .order_by(RequestEvent.id.desc())
        .limit(1)
    ).first()


# ---------- reading ----------


def can_view(session: Session, who: Principal, req: Request) -> bool:
    if who.kind == "student":
        return who.id == req.requester_student_id
    return wf.can_decide(session, who, req) or who.has_role("super_admin")


def list_for(
    session: Session, who: Principal, *, status: str | None = None, limit: int = 50, offset: int = 0
) -> list[Request]:
    stmt = select(Request).where(Request.kind == wf.KIND)
    if who.kind == "student":
        stmt = stmt.where(Request.requester_student_id == who.id)
    elif not who.has_role("admin", "super_admin"):
        hostels = [str(s.hostel_id) for s in who.scopes if s.role == "warden" and s.hostel_id]
        cond = Request.payload["hostel_id"].astext.in_(hostels) if hostels else text("false")
        if who.has_role("proctor", "hod"):
            # campus passes of the students they look after; trimmed per row below
            cond = or_(cond, Request.payload["campus"].astext == "true")
        stmt = stmt.where(cond)
    if status:
        stmt = stmt.where(Request.status == status)
    rows = list(
        session.scalars(
            stmt.order_by(Request.created_at.desc(), Request.id.desc()).limit(limit).offset(offset)
        )
    )
    if who.kind == "staff" and not who.has_role("admin", "super_admin"):
        rows = [r for r in rows if can_view(session, who, r)]  # a proctor sees only their own
    return rows
