# ruff: noqa: E501
"""Venues (halls, labs, grounds, vehicles) and booking them without clashes."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import ClubLeader, Staff, Student, Venue, VenueBooking
from app.notify import service as notify
from app.security.principal import Principal
from app.services.qol import QolError

LONGEST = timedelta(hours=12)
PRACTICE_MAX = timedelta(hours=2)  # a student's own slot on a ground
PRACTICE_LIVE = 3  # upcoming practice slots one student may hold


def _may(who: Principal) -> None:
    if not who.has_role("estates", "admin", "super_admin", "principal", "vice_principal"):
        raise eng.NotAllowed("not allowed")


def venues(session: Session) -> list[dict]:
    return [{"id": v.id, "name": v.name, "kind": v.kind, "capacity": v.capacity} for v in session.scalars(select(Venue).where(Venue.active).order_by(Venue.kind, Venue.name))]


def add_venue(session: Session, who: Principal, name: str, kind: str, capacity: int) -> dict:
    _may(who)
    name = (name or "").strip()
    if not name or capacity < 1 or kind not in ("hall", "lab", "classroom", "ground", "vehicle"):
        raise QolError("give a name, a kind and a capacity")
    if session.scalar(select(Venue).where(Venue.name == name)):
        raise QolError("there is already a venue with this name")
    v = Venue(name=name[:80], kind=kind, capacity=capacity)
    session.add(v)
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="venue.added", object_type="venue", object_id=str(v.id), detail={"name": name})
    return {"id": v.id, "name": v.name, "kind": v.kind, "capacity": v.capacity}


def _clash(session: Session, venue_id: int, start: datetime, end: datetime, ignore: int | None = None) -> VenueBooking | None:
    q = select(VenueBooking).where(VenueBooking.venue_id == venue_id, VenueBooking.status == "approved", VenueBooking.starts_at < end, VenueBooking.ends_at > start)
    if ignore:
        q = q.where(VenueBooking.id != ignore)
    return session.scalars(q.limit(1)).first()


def _dict(session: Session, b: VenueBooking, staff: bool = False) -> dict:
    v = session.get(Venue, b.venue_id)
    out = {"id": b.id, "reference": b.reference, "venue": v.name, "purpose": b.purpose, "attendees": b.attendees, "starts_at": b.starts_at.isoformat(), "ends_at": b.ends_at.isoformat(), "status": b.status, "decision_note": b.decision_note}
    if staff:
        out["by"] = session.get(Student, b.student_id).full_name if b.student_id else session.get(Staff, b.staff_id).full_name
        out["clash"] = bool(_clash(session, b.venue_id, b.starts_at, b.ends_at, b.id)) if b.status == "requested" else False
    return out


def book(session: Session, who: Principal, *, venue_id: int, starts_at: datetime, ends_at: datetime, purpose: str, attendees: int, club_id: int | None = None) -> dict:
    v = session.get(Venue, venue_id)
    if v is None or not v.active:
        raise QolError("no such venue")
    now = datetime.now(UTC)
    if starts_at.tzinfo is None:
        starts_at, ends_at = starts_at.replace(tzinfo=UTC), ends_at.replace(tzinfo=UTC)
    if starts_at < now - timedelta(minutes=5):
        raise QolError("the start time has already passed")
    if ends_at <= starts_at or ends_at - starts_at > LONGEST:
        raise QolError("a booking is between a minute and 12 hours long")
    if not (purpose or "").strip():
        raise QolError("say what it is for")
    if attendees < 1 or attendees > v.capacity:
        raise QolError(f"{v.name} holds {v.capacity} people")
    sid = stf = None
    practice = who.kind == "student" and club_id is None and v.kind == "ground"
    if practice:
        if ends_at - starts_at > PRACTICE_MAX:
            raise QolError("a practice slot is up to 2 hours; clubs can book longer")
        live = session.scalar(select(func.count()).select_from(VenueBooking).where(VenueBooking.student_id == who.id, VenueBooking.club_id.is_(None), VenueBooking.status == "approved", VenueBooking.ends_at > now))
        if live >= PRACTICE_LIVE:
            raise QolError(f"you already hold {PRACTICE_LIVE} upcoming practice slots; cancel one first")
        sid = who.id
    elif who.kind == "student":
        if club_id is None or not session.scalar(select(ClubLeader).where(ClubLeader.club_id == club_id, ClubLeader.student_id == who.id)):
            raise QolError("students book through the club they lead; ask your club leader")
        sid = who.id
    else:
        stf = who.id
        club_id = None
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": 8_000_000 + venue_id})
    if (c := _clash(session, venue_id, starts_at, ends_at)):
        raise QolError(f"{v.name} is already booked {c.starts_at:%d %b %H:%M} to {c.ends_at:%H:%M}")
    b = VenueBooking(reference="tmp-" + uuid.uuid4().hex[:10], venue_id=venue_id, student_id=sid, staff_id=stf, club_id=club_id, purpose=purpose.strip()[:200], attendees=attendees, starts_at=starts_at, ends_at=ends_at, status="approved" if practice else "requested")
    session.add(b)
    session.flush()
    b.reference = f"BKG-{now.year}-{b.id:06d}"
    audit.record(session, actor_kind=who.kind, actor_key=who.key, action="venue.requested", object_type="venue_booking", object_id=b.reference, detail={"venue": v.name})
    return _dict(session, b)


def mine(session: Session, who: Principal) -> list[dict]:
    col = VenueBooking.student_id if who.kind == "student" else VenueBooking.staff_id
    return [_dict(session, b) for b in session.scalars(select(VenueBooking).where(col == who.id).order_by(VenueBooking.starts_at.desc()).limit(50))]


def cancel(session: Session, who: Principal, bid: int) -> dict:
    b = session.get(VenueBooking, bid)
    mine_ = b is not None and ((who.kind == "student" and b.student_id == who.id) or (who.kind == "staff" and b.staff_id == who.id))
    if not mine_ or b.status not in ("requested", "approved"):
        raise QolError("not found")
    b.status = "cancelled"
    return _dict(session, b)


def queue(session: Session, who: Principal) -> list[dict]:
    _may(who)
    return [_dict(session, b, staff=True) for b in session.scalars(select(VenueBooking).where(VenueBooking.status == "requested").order_by(VenueBooking.starts_at).limit(100))]


def decide(session: Session, who: Principal, bid: int, approve: bool, note: str = "") -> dict:
    _may(who)
    b = session.get(VenueBooking, bid)
    if b is None or b.status != "requested":
        raise QolError("not found")
    if b.staff_id == who.id:
        raise eng.NotAllowed("you cannot decide your own booking")
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": 8_000_000 + b.venue_id})
    if approve and (c := _clash(session, b.venue_id, b.starts_at, b.ends_at, b.id)):
        raise QolError(f"clashes with {c.reference} ({c.starts_at:%d %b %H:%M} to {c.ends_at:%H:%M})")
    b.status = "approved" if approve else "rejected"
    b.decided_by_staff_id, b.decision_note = who.id, (note or "")[:300] or None
    who_to = ("student", b.student_id) if b.student_id else ("staff", b.staff_id)
    notify.enqueue(session, who_to, "section.update", {"what": f"Booking {b.reference}", "status": b.status, "note": note or ""}, dedupe=f"book:{b.id}:{b.status}")
    audit.record(session, actor_kind="staff", actor_key=who.key, action=f"venue.{b.status}", object_type="venue_booking", object_id=b.reference, detail={})
    return _dict(session, b, staff=True)


def schedule(session: Session, venue_id: int, day) -> list[dict]:
    a = datetime(day.year, day.month, day.day, tzinfo=UTC)
    rows = session.scalars(select(VenueBooking).where(VenueBooking.venue_id == venue_id, VenueBooking.status == "approved", VenueBooking.starts_at < a + timedelta(days=1), VenueBooking.ends_at > a).order_by(VenueBooking.starts_at))
    return [{"purpose": b.purpose, "starts_at": b.starts_at.isoformat(), "ends_at": b.ends_at.isoformat()} for b in rows]
