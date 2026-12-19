# ruff: noqa: E501
"""Lost and found: anyone posts what they lost or found; the owner claims; the poster hands over."""

from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.engine import requests as eng
from app.models import LostFound, Staff, Student
from app.notify import service as notify
from app.security.principal import Principal


class LostFoundError(eng.EngineError):
    pass


def post(
    session: Session,
    who: Principal,
    *,
    kind: str,
    title: str,
    description: str,
    place: str | None,
    day: date,
    holding: str | None,
) -> LostFound:
    title = title.strip()
    if kind not in ("lost", "found") or not 3 <= len(title) <= 100:
        raise LostFoundError("say whether it is lost or found, and what it is")
    if day > date.today():
        raise LostFoundError("the day cannot be in the future")
    item = LostFound(kind=kind, title=title, description=(description or "").strip()[:500], place=(place or "").strip()[:100] or None,
                     day=day, holding=(holding or "").strip()[:100] or None)  # fmt: skip
    if who.kind == "student":
        item.posted_by_student_id = who.id
    else:
        item.posted_by_staff_id = who.id
    session.add(item)
    session.flush()
    return item


def _can_close(who: Principal, item: LostFound) -> bool:
    if who.kind == "student":
        return item.posted_by_student_id == who.id
    return (
        who.has_role("guard", "admin", "super_admin", "warden") or item.posted_by_staff_id == who.id
    )


def _poster(session: Session, item: LostFound) -> str:
    if item.posted_by_student_id:
        return session.get(Student, item.posted_by_student_id).full_name
    return session.get(Staff, item.posted_by_staff_id).full_name


def _dict(session: Session, who: Principal, item: LostFound) -> dict:
    mine = who.kind == "student" and item.posted_by_student_id == who.id
    d = {"id": item.id, "kind": item.kind, "title": item.title, "description": item.description, "place": item.place,
         "day": item.day.isoformat(), "status": item.status, "holding": item.holding, "mine": mine, "can_close": _can_close(who, item),
         "claimed_by_me": who.kind == "student" and item.claimed_by_student_id == who.id}  # fmt: skip
    if _can_close(who, item) and item.claimed_by_student_id:
        c = session.get(
            Student, item.claimed_by_student_id
        )  # only the one handing it over sees who is claiming
        d["claim"] = {
            "name": c.full_name,
            "registration_no": c.registration_no,
            "note": item.claim_note,
        }
    d["posted_by"] = _poster(session, item) if mine or who.kind == "staff" else None
    return d


def listing(
    session: Session, who: Principal, *, kind: str | None = None, q: str = "", status: str = "open"
) -> list[dict]:
    stmt = select(LostFound).order_by(LostFound.id.desc()).limit(80)
    if status != "all":
        stmt = stmt.where(
            LostFound.status.in_(("open", "claimed"))
            if status == "open"
            else LostFound.status == status
        )
    if kind in ("lost", "found"):
        stmt = stmt.where(LostFound.kind == kind)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                LostFound.title.ilike(like),
                LostFound.description.ilike(like),
                LostFound.place.ilike(like),
            )
        )
    return [_dict(session, who, i) for i in session.scalars(stmt)]


def claim(session: Session, who: Principal, item_id: int, note: str) -> LostFound:
    item = session.get(LostFound, item_id, with_for_update=True)
    if who.kind != "student" or item is None or item.status != "open":
        raise eng.NotAllowed("not found")
    if item.posted_by_student_id == who.id:
        raise LostFoundError("you posted this one")
    if not 5 <= len((note or "").strip()) <= 300:
        raise LostFoundError(
            "describe something only the owner would know (colour, marks, contents)"
        )
    item.status, item.claimed_by_student_id, item.claim_note = "claimed", who.id, note.strip()
    if item.posted_by_student_id:
        notify.enqueue(session, ("student", item.posted_by_student_id), "lostfound.claim", {"title": item.title[:60]}, dedupe=f"lf-claim:{item.id}:{who.id}")  # fmt: skip
    session.flush()
    return item


def resolve(session: Session, who: Principal, item_id: int, *, handed_over: bool) -> LostFound:
    """Close it (handed over, or withdrawn), or put it back as open when the claim was wrong."""
    item = session.get(LostFound, item_id)
    if item is None or not _can_close(who, item):
        raise eng.NotAllowed("not found")
    if handed_over:
        item.status = "closed"
    else:
        item.status, item.claimed_by_student_id, item.claim_note = "open", None, None
    session.flush()
    return item
