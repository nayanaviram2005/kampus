# ruff: noqa: E501
"""Hostel: my room, free beds, room changes and swaps, occupancy for the warden."""

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Bed, BedAllotment, Block, Hostel, Room, RoomChange, Student
from app.notify import service as notify
from app.security.principal import Principal
from app.services.qol import QolError

OPEN = ("submitted",)


def _where(session: Session, student_id: int) -> dict | None:
    row = session.execute(
        select(Hostel, Block, Room, Bed, BedAllotment)
        .select_from(BedAllotment)
        .join(Bed, Bed.id == BedAllotment.bed_id)
        .join(Room, Room.id == Bed.room_id)
        .join(Block, Block.id == Room.block_id)
        .join(Hostel, Hostel.id == Block.hostel_id)
        .where(BedAllotment.student_id == student_id, BedAllotment.to_date.is_(None))
    ).first()
    if row is None:
        return None
    h, b, r, bed, al = row
    return {"hostel_id": h.id, "hostel": h.name, "block": b.name, "room": r.number, "room_id": r.id, "floor": r.floor, "bed_id": bed.id, "bed": bed.label, "since": al.from_date.isoformat(), "curfew": h.curfew_time.strftime("%H:%M")}


def _bed_label(session: Session, bed_id: int) -> str:
    r = session.execute(select(Hostel.name, Block.name, Room.number, Bed.label).select_from(Bed).join(Room, Room.id == Bed.room_id).join(Block, Block.id == Room.block_id).join(Hostel, Hostel.id == Block.hostel_id).where(Bed.id == bed_id)).first()
    return f"{r[1]} · room {r[2]} · bed {r[3]}" if r else "?"


def my_room(session: Session, who: Principal) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    here = _where(session, who.id)
    if here is None:
        return {"room": None}
    mates = session.execute(
        select(Student.full_name, Bed.label).select_from(BedAllotment).join(Bed, Bed.id == BedAllotment.bed_id)
        .join(Student, Student.id == BedAllotment.student_id)
        .where(Bed.room_id == here["room_id"], BedAllotment.to_date.is_(None), Student.id != who.id)
    ).all()
    return {"room": here, "roommates": [{"name": n, "bed": b} for n, b in mates], "requests": [_dict(session, r) for r in session.scalars(select(RoomChange).where(RoomChange.student_id == who.id).order_by(RoomChange.id.desc()).limit(10))], "incoming": [_dict(session, r) for r in session.scalars(select(RoomChange).where(RoomChange.swap_with_student_id == who.id, RoomChange.status == "submitted", RoomChange.swap_consent.is_(False)))]}


def free_beds(session: Session, who: Principal) -> list[dict]:
    here = _where(session, who.id) if who.kind == "student" else None
    if here is None:
        raise eng.NotAllowed("only hostel residents choose a bed")
    taken = select(BedAllotment.bed_id).where(BedAllotment.to_date.is_(None))
    rows = session.execute(
        select(Bed.id, Block.name, Room.number, Room.floor, Bed.label)
        .select_from(Bed).join(Room, Room.id == Bed.room_id).join(Block, Block.id == Room.block_id)
        .where(Block.hostel_id == here["hostel_id"], Room.status == "active", Bed.id.not_in(taken))
        .order_by(Block.name, Room.number, Bed.label).limit(200)
    ).all()
    return [{"bed_id": i, "label": f"{b} · room {n} · bed {lb}", "floor": f} for i, b, n, f, lb in rows]


def _dict(session: Session, r: RoomChange, staff: bool = False) -> dict:
    out = {"id": r.id, "reference": r.reference, "kind": r.kind, "status": r.status, "reason": r.reason, "wanted": _bed_label(session, r.wanted_bed_id) if r.wanted_bed_id else None, "decision_note": r.decision_note, "created_at": r.created_at.isoformat()}
    if r.swap_with_student_id:
        o = session.get(Student, r.swap_with_student_id)
        out.update(swap_with=o.full_name, swap_consent=r.swap_consent)
    if staff:
        s = session.get(Student, r.student_id)
        out.update(student=s.full_name, registration_no=s.registration_no, current=(_where(session, s.id) or {}))
    return out


def request_change(session: Session, who: Principal, *, kind: str, bed_id: int | None, swap_reg: str | None, reason: str) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    here = _where(session, who.id)
    if here is None:
        raise QolError("you do not have a hostel room")
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise QolError("say why, in a sentence")
    if session.scalar(select(func.count()).select_from(RoomChange).where(RoomChange.student_id == who.id, RoomChange.status.in_(OPEN))):
        raise QolError("you already have a room change waiting; cancel it first")
    other = None
    if kind == "move":
        if not bed_id or bed_id not in {b["bed_id"] for b in free_beds(session, who)}:
            raise QolError("pick a bed from the free list")
    elif kind == "swap":
        other = session.scalar(select(Student).where(Student.registration_no == (swap_reg or "").strip()))
        o_here = _where(session, other.id) if other else None
        if other is None or o_here is None or other.id == who.id:
            raise QolError("that student is not a hostel resident")
        if o_here["hostel_id"] != here["hostel_id"]:
            raise QolError("a swap is only possible inside the same hostel")
    else:
        raise QolError("kind must be move or swap")
    r = RoomChange(reference="tmp-" + uuid.uuid4().hex[:10], student_id=who.id, kind=kind, wanted_bed_id=bed_id if kind == "move" else None, swap_with_student_id=other.id if other else None, reason=reason[:300])
    session.add(r)
    session.flush()
    r.reference = f"RCH-{datetime.now(UTC).year}-{r.id:06d}"
    if other:
        notify.enqueue(session, ("student", other.id), "section.update", {"what": "Room swap", "status": "needs your reply", "note": f"{session.get(Student, who.id).full_name} wants to swap rooms with you. Open Hostel to accept or decline."}, dedupe=f"rchg:{r.id}:ask")
    audit.record(session, actor_kind="student", actor_key=who.key, action="hostel.room_change", object_type="room_change", object_id=r.reference, detail={"kind": kind})
    return _dict(session, r)


def consent(session: Session, who: Principal, rid: int, accept: bool) -> dict:
    r = session.get(RoomChange, rid)
    if r is None or r.swap_with_student_id != who.id or r.status != "submitted":
        raise QolError("not found")
    if accept:
        r.swap_consent = True
    else:
        r.status, r.decision_note, r.decided_at = "rejected", "The other student declined the swap.", datetime.now(UTC)
    notify.enqueue(session, ("student", r.student_id), "section.update", {"what": "Room swap", "status": "accepted by your roommate, waiting for the warden" if accept else "declined", "note": ""}, dedupe=f"rchg:{r.id}:consent{int(accept)}")
    return _dict(session, r)


def cancel(session: Session, who: Principal, rid: int) -> dict:
    r = session.get(RoomChange, rid)
    if r is None or r.student_id != who.id or r.status != "submitted":
        raise QolError("not found")
    r.status = "cancelled"
    return _dict(session, r)


def _hostels(who: Principal) -> list[int] | None:
    if who.has_role("admin", "super_admin", "principal", "vice_principal"):
        return None
    return [s.hostel_id for s in who.scopes if s.role == "warden" and s.hostel_id]


def _may(who: Principal) -> None:
    if not who.has_role("warden", "admin", "super_admin", "principal", "vice_principal"):
        raise eng.NotAllowed("not allowed")


def queue(session: Session, who: Principal) -> list[dict]:
    _may(who)
    hs = _hostels(who)
    out = []
    for r in session.scalars(select(RoomChange).where(RoomChange.status == "submitted").order_by(RoomChange.id)):
        d = _dict(session, r, staff=True)
        if hs is not None and d["current"].get("hostel_id") not in hs:
            continue
        d["waiting_on_roommate"] = r.kind == "swap" and not r.swap_consent
        out.append(d)
    return out


def decide(session: Session, who: Principal, rid: int, approve: bool, note: str = "") -> dict:
    _may(who)
    r = session.get(RoomChange, rid)
    if r is None or r.status != "submitted":
        raise QolError("not found")
    here = _where(session, r.student_id)
    hs = _hostels(who)
    if here is None or (hs is not None and here["hostel_id"] not in hs):
        raise eng.NotAllowed("not allowed")
    today = date.today()
    if approve:
        if r.kind == "swap" and not r.swap_consent:
            raise QolError("the other student has not agreed to the swap yet")
        if r.kind == "move":
            taken = session.scalar(select(func.count()).select_from(BedAllotment).where(BedAllotment.bed_id == r.wanted_bed_id, BedAllotment.to_date.is_(None)))
            if taken:
                raise QolError("that bed has been taken; ask the student to choose another")
            _close(session, r.student_id, today)
            session.add(BedAllotment(student_id=r.student_id, bed_id=r.wanted_bed_id, from_date=today))
        else:
            other_here = _where(session, r.swap_with_student_id)
            if other_here is None:
                raise QolError("the other student no longer has a bed")
            a, b = here["bed_id"], other_here["bed_id"]
            _close(session, r.student_id, today)
            _close(session, r.swap_with_student_id, today)
            session.add(BedAllotment(student_id=r.student_id, bed_id=b, from_date=today))
            session.add(BedAllotment(student_id=r.swap_with_student_id, bed_id=a, from_date=today))
    r.status = "approved" if approve else "rejected"
    r.decided_by_staff_id, r.decision_note, r.decided_at = who.id, (note or "")[:300] or None, datetime.now(UTC)
    for sid in {r.student_id, r.swap_with_student_id} - {None}:
        notify.enqueue(session, ("student", sid), "section.update", {"what": "Room change " + r.reference, "status": r.status, "note": note or ""}, dedupe=f"rchg:{r.id}:{r.status}:{sid}")
    audit.record(session, actor_kind="staff", actor_key=who.key, action=f"hostel.room_change.{r.status}", object_type="room_change", object_id=r.reference, detail={})
    return _dict(session, r, staff=True)


def _close(session: Session, student_id: int, today: date) -> None:
    al = session.scalar(select(BedAllotment).where(BedAllotment.student_id == student_id, BedAllotment.to_date.is_(None)))
    al.to_date = max(today, al.from_date)
    session.flush()


def occupancy(session: Session, who: Principal) -> list[dict]:
    _may(who)
    hs = _hostels(who)
    taken = select(BedAllotment.bed_id).where(BedAllotment.to_date.is_(None)).scalar_subquery()
    stmt = (
        select(Hostel.id, Hostel.name, Block.name, func.count(Bed.id), func.count(Bed.id).filter(Bed.id.in_(taken)))
        .select_from(Bed).join(Room, Room.id == Bed.room_id).join(Block, Block.id == Room.block_id).join(Hostel, Hostel.id == Block.hostel_id)
        .where(Room.status == "active").group_by(Hostel.id, Hostel.name, Block.name).order_by(Hostel.name, Block.name)
    )
    return [{"hostel": h, "block": b, "beds": n, "occupied": o, "free": n - o} for hid, h, b, n, o in session.execute(stmt) if hs is None or hid in hs]
