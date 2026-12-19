"""Filing, finding and managing complaints. Rules that belong to the complaint workflow only."""

import hashlib
from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.engine import requests as eng
from app.models import (
    Bed,
    BedAllotment,
    Block,
    Request,
    RequestEvent,
    Room,
    Staff,
    StaffRole,
    Student,
)  # fmt: skip
from app.notify import service as notify
from app.security.principal import Principal
from app.workflows import complaint as wf

MIN_TEXT, MAX_TEXT = 10, 1000


class ComplaintError(eng.EngineError):
    pass


def _location(session: Session, student: Student, free_text: str | None) -> dict:
    row = session.execute(
        select(Room.id, Room.number, Block.name, Block.hostel_id)
        .select_from(BedAllotment)
        .join(Bed, Bed.id == BedAllotment.bed_id)
        .join(Room, Room.id == Bed.room_id)
        .join(Block, Block.id == Room.block_id)
        .where(BedAllotment.student_id == student.id, BedAllotment.to_date.is_(None))
    ).first()
    if row:
        room_id, number, block, hostel_id = row
        from app.models import Hostel

        hostel = session.get(Hostel, hostel_id).name
        return {"room_id": room_id, "hostel_id": hostel_id,
                "place": f"{hostel}, block {block}, room {number}"}  # fmt: skip
    if not free_text or not free_text.strip():
        raise ComplaintError("say where the problem is (you have no hostel room on record)")
    return {"room_id": None, "hostel_id": None, "place": free_text.strip()[:120]}


def file_complaint(
    session: Session, who: Principal, *, category: str, description: str,
    location: str | None = None, asset_tag: str | None = None, now: datetime | None = None,
    filed_by: Principal | None = None,
) -> tuple[Request, bool]:  # fmt: skip
    """Returns (request, already_reported). If the same problem is already open in the same
    room, the student is added to it ("me too") instead of creating a second ticket."""
    if who.kind != "student":
        raise eng.NotAllowed("only students file complaints")
    if category not in wf.CATEGORIES:
        raise ComplaintError(f"category must be one of {sorted(wf.CATEGORIES)}")
    description = (description or "").strip()
    if not MIN_TEXT <= len(description) <= MAX_TEXT:
        raise ComplaintError(f"describe the problem in {MIN_TEXT} to {MAX_TEXT} characters")

    student = session.get(Student, who.id)
    place = _location(session, student, location)
    spot = f"{category}:{place['room_id'] or place['place']}"

    # Two roommates reporting the same broken fan at the same moment must not both create a
    # ticket, so serialise on the (category, room) pair for the length of this transaction.
    lock = int.from_bytes(hashlib.sha256(spot.encode()).digest()[:8], "big", signed=True)
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock})

    existing = session.scalars(
        select(Request).where(
            Request.kind == wf.KIND,
            Request.closed_at.is_(None),
            Request.payload["category"].astext == category,
            Request.payload["spot"].astext == spot,
        )
    ).first()
    if existing:
        also = existing.payload.get("also_reported_by", [])
        if student.id != existing.requester_student_id and student.id not in also:
            existing.payload = {**existing.payload, "also_reported_by": [*also, student.id]}
            existing.version += 1
        return existing, True

    payload = {
        "category": category, "description": description, "spot": spot,
        "asset_tag": (asset_tag or "").strip() or None, "also_reported_by": [], **place,
    }  # fmt: skip
    if filed_by is not None:
        payload["filed_by"] = filed_by.key  # a warden filed this for the student
    req = eng.create_request(
        session, kind=wf.KIND, requester_student_id=student.id, actor=filed_by or who,
        payload=payload, priority=wf.PRIORITY_OF.get(category, "normal"), now=now,
    )  # fmt: skip
    notify.enqueue(
        session, ("student", student.id), "request.created", {"reference": req.reference},
        channels=wf._channels(student), dedupe=f"{req.reference}:created", request_id=req.id,
    )  # fmt: skip
    for staff_id in _hostel_wardens(session, place["hostel_id"]):
        notify.enqueue(
            session, ("staff", staff_id), "complaint.new",
            {"reference": req.reference, "category": category, "place": place["place"]},
            dedupe=f"{req.reference}:new:{staff_id}", request_id=req.id,
        )  # fmt: skip
    return req, False


def _hostel_wardens(session: Session, hostel_id: int | None) -> list[int]:
    if hostel_id is None:
        stmt = select(StaffRole.staff_id).where(StaffRole.role.in_(("admin", "super_admin")))
    else:
        stmt = select(StaffRole.staff_id).where(
            StaffRole.role == "warden", StaffRole.hostel_id == hostel_id
        )
    return sorted(set(session.scalars(stmt)))


def can_view(session: Session, who: Principal, req: Request) -> bool:
    if who.kind == "student":
        return who.id == req.requester_student_id or who.id in req.payload.get(
            "also_reported_by", []
        )
    return (
        wf.is_manager_of(session, who, req)
        or who.id == req.assignee_staff_id
        or who.has_role("super_admin")
    )


def assign(
    session: Session, who: Principal, req: Request, technician_code: str, *,
    note: str | None = None, expected_version: int | None = None,
) -> Request:  # fmt: skip
    tech = session.scalar(
        select(Staff)
        .join(StaffRole)
        .where(
            Staff.staff_code == technician_code.strip().upper(),
            StaffRole.role == "technician",
            Staff.status == "active",
        )
    )
    if tech is None:
        raise ComplaintError("that person is not an active technician")
    wanted = wf.CATEGORIES[req.payload["category"]]
    if wanted:
        trades = set(
            session.scalars(
                select(StaffRole.trade).where(
                    StaffRole.staff_id == tech.id, StaffRole.role == "technician"
                )
            )
        )
        if wanted not in trades:
            raise ComplaintError(f"this needs a {wanted}")
    action = "reassign" if req.status in ("assigned", "in_progress") else "assign"
    return eng.transition(session, req.id, action, who, note=note, assignee_staff_id=tech.id,
                          expected_version=expected_version)  # fmt: skip


def list_for(
    session: Session, who: Principal, *, status: str | None = None, limit: int = 50, offset: int = 0
) -> list[Request]:
    stmt = select(Request).where(Request.kind == wf.KIND)
    if who.kind == "student":
        stmt = stmt.where(Request.requester_student_id == who.id)
    elif who.has_role("admin", "super_admin"):
        pass
    else:
        hostels = [s.hostel_id for s in who.scopes if s.role == "warden" and s.hostel_id]
        from sqlalchemy import or_

        stmt = stmt.where(
            or_(
                Request.assignee_staff_id == who.id,
                Request.payload["hostel_id"].astext.in_([str(h) for h in hostels]) if hostels
                else text("false"),
            )
        )  # fmt: skip
    if status:
        stmt = stmt.where(Request.status == status)
    return list(
        session.scalars(
            stmt.order_by(Request.created_at.desc(), Request.id.desc()).limit(limit).offset(offset)
        )
    )


def timeline(session: Session, req: Request) -> list[RequestEvent]:
    return list(
        session.scalars(
            select(RequestEvent).where(RequestEvent.request_id == req.id).order_by(RequestEvent.id)
        )
    )
