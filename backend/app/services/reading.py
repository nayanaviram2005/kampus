# ruff: noqa: E501
"""Library reading-room seats. The librarian sets up rooms; a student books one seat for 1 to 4 hours
today or tomorrow, never two overlapping, never more than the room has, and can cancel."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import ReadingRoom, SeatBooking
from app.security.principal import Principal
from app.services.qol import QolError

MANAGE = ("librarian", "admin", "super_admin")


def _manage(who: Principal) -> None:
    if who.kind != "staff" or not who.has_role(*MANAGE):
        raise eng.NotAllowed("not allowed")


def _used(session: Session, room_id: int, a: datetime, b: datetime) -> int:
    return session.scalar(select(func.count()).select_from(SeatBooking).where(SeatBooking.room_id == room_id, SeatBooking.cancelled.is_(False), SeatBooking.starts_at < b, SeatBooking.ends_at > a)) or 0


def rooms(session: Session, who: Principal, starts_at: datetime | None = None, hours: int = 2) -> list[dict]:
    a = starts_at or datetime.now(UTC)
    b = a + timedelta(hours=hours)
    return [{"id": r.id, "name": r.name, "seats": r.seats, "free": max(0, r.seats - _used(session, r.id, a, b))} for r in session.scalars(select(ReadingRoom).where(ReadingRoom.active.is_(True)).order_by(ReadingRoom.name))]


def add_room(session: Session, who: Principal, name: str, seats: int) -> dict:
    _manage(who)
    name = name.strip()
    if not name or not 1 <= seats <= 500:
        raise QolError("give a name and 1 to 500 seats")
    if session.scalar(select(ReadingRoom.id).where(ReadingRoom.name == name)):
        raise QolError("a room with this name exists")
    r = ReadingRoom(name=name, seats=seats)
    session.add(r)
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="reading_room.added", object_type="reading_room", object_id=str(r.id), detail={"seats": seats})
    return {"id": r.id, "name": r.name, "seats": r.seats, "free": r.seats}


def book(session: Session, who: Principal, room_id: int, starts_at: datetime, hours: int) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    now = datetime.now(UTC)
    if starts_at.tzinfo is None:
        starts_at = starts_at.replace(tzinfo=UTC)
    if not 1 <= hours <= 4:
        raise QolError("book 1 to 4 hours")
    if starts_at < now - timedelta(minutes=15) or starts_at > now + timedelta(days=1):
        raise QolError("book from now up to a day ahead")
    end = starts_at + timedelta(hours=hours)
    room = session.get(ReadingRoom, room_id)
    if room is None or not room.active:
        raise QolError("not found")
    if session.scalar(select(SeatBooking.id).where(SeatBooking.student_id == who.id, SeatBooking.cancelled.is_(False), SeatBooking.starts_at < end, SeatBooking.ends_at > starts_at)):
        raise QolError("you already have a seat in that time")
    if _used(session, room.id, starts_at, end) >= room.seats:
        raise QolError("this room is full then")
    b = SeatBooking(room_id=room.id, student_id=who.id, starts_at=starts_at, ends_at=end)
    session.add(b)
    session.flush()
    return _d(room, b)


def _d(room: ReadingRoom, b: SeatBooking) -> dict:
    return {"id": b.id, "room": room.name, "starts_at": b.starts_at.isoformat(), "ends_at": b.ends_at.isoformat(), "cancelled": b.cancelled}


def mine(session: Session, who: Principal) -> list[dict]:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    rows = session.execute(select(SeatBooking, ReadingRoom).join(ReadingRoom, ReadingRoom.id == SeatBooking.room_id).where(SeatBooking.student_id == who.id, SeatBooking.cancelled.is_(False), SeatBooking.ends_at > datetime.now(UTC)).order_by(SeatBooking.starts_at))
    return [_d(r, b) for b, r in rows]


def cancel(session: Session, who: Principal, bid: int) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    b = session.get(SeatBooking, bid)
    if b is None or b.student_id != who.id:
        raise QolError("not found")
    b.cancelled = True
    return _d(session.get(ReadingRoom, b.room_id), b)
