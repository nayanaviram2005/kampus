# ruff: noqa: E501
"""Mess menu, anonymous meal feedback, and rebates for days away."""

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import (
    Bed,
    BedAllotment,
    Block,
    Hostel,
    Mess,
    MessFeedback,
    MessMenu,
    MessRebate,
    Room,
    Student,
)
from app.notify import service as notify
from app.security.principal import Principal

MEALS = ("breakfast", "lunch", "snacks", "dinner")
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
RATE = 100  # rupees returned per full day away
MIN_DAYS = 3


class MessError(eng.EngineError):
    pass


def mess_of(session: Session, student_id: int) -> int | None:
    return session.scalar(
        select(Hostel.mess_id).join(Block, Block.hostel_id == Hostel.id).join(Room, Room.block_id == Block.id)
        .join(Bed, Bed.room_id == Room.id).join(BedAllotment, BedAllotment.bed_id == Bed.id)
        .where(BedAllotment.student_id == student_id, BedAllotment.to_date.is_(None))
    )  # fmt: skip


def manages(who: Principal, mess_id: int) -> bool:
    return who.kind == "staff" and (
        who.has_role("admin", "super_admin")
        or any(s.role == "mess_manager" and s.mess_id == mess_id for s in who.scopes)
    )


def _which(session: Session, who: Principal, mess_id: int | None) -> int:
    if who.kind == "student":
        mid = mess_of(session, who.id)
        if mid is None:
            raise eng.NotAllowed("the mess is for hostel residents")
        return mid
    if mess_id is None:
        mine = [s.mess_id for s in who.scopes if s.role == "mess_manager" and s.mess_id]
        if not mine:
            raise MessError("choose a mess")
        mess_id = mine[0]
    if not manages(who, mess_id):
        raise eng.NotAllowed("not found")
    return mess_id


def messes(session: Session, who: Principal) -> list[dict]:
    return [
        {"id": m.id, "name": m.name}
        for m in session.scalars(select(Mess).order_by(Mess.name))
        if who.kind == "staff" and manages(who, m.id)
    ]


def set_menu(session: Session, who: Principal, mess_id: int, entries: list[dict]) -> int:
    if not manages(who, mess_id):
        raise eng.NotAllowed("not found")
    n = 0
    for e in entries:
        wd, meal, items = int(e.get("weekday", -1)), e.get("meal"), (e.get("items") or "").strip()
        if not 0 <= wd <= 6 or meal not in MEALS or len(items) > 300:
            raise MessError("each entry needs a weekday, a meal and what is served")
        row = session.get(MessMenu, (mess_id, wd, meal))
        if not items:
            if row:
                session.delete(row)
            continue
        if row is None:
            session.add(MessMenu(mess_id=mess_id, weekday=wd, meal=meal, items=items))
        else:
            row.items = items
        n += 1
    audit.record(session, actor_kind="staff", actor_key=who.key, action="mess.menu", object_type="mess", object_id=mess_id, detail={"entries": n})  # fmt: skip
    session.flush()
    return n


def menu(session: Session, who: Principal, mess_id: int | None = None) -> dict:
    mid = _which(session, who, mess_id)
    rows = session.scalars(select(MessMenu).where(MessMenu.mess_id == mid)).all()
    grid = {d: {m: "" for m in MEALS} for d in range(7)}
    for r in rows:
        grid[r.weekday][r.meal] = r.items
    return {"mess": session.get(Mess, mid).name, "mess_id": mid, "today": date.today().weekday(),
            "days": [{"weekday": d, "name": DAYS[d], **grid[d]} for d in range(7)], "can_edit": manages(who, mid)}  # fmt: skip


def give_feedback(
    session: Session, who: Principal, *, day: date, meal: str, rating: int, comment: str | None
) -> MessFeedback:
    mid = _which(session, who, None)
    if who.kind != "student" or meal not in MEALS or not 1 <= rating <= 5:
        raise MessError("choose a meal and a rating from 1 to 5")
    if not date.today() - timedelta(days=2) <= day <= date.today():
        raise MessError("feedback is for the last two days")
    f = session.scalar(
        select(MessFeedback).where(
            MessFeedback.student_id == who.id, MessFeedback.day == day, MessFeedback.meal == meal
        )
    )
    if f is None:
        f = MessFeedback(student_id=who.id, mess_id=mid, day=day, meal=meal, rating=rating)
        session.add(f)
    f.rating, f.comment = rating, (comment or "").strip()[:300] or None
    session.flush()
    return f


def feedback_summary(session: Session, who: Principal, mess_id: int | None = None) -> dict:
    mid = _which(session, who, mess_id)
    if who.kind == "student":
        raise eng.NotAllowed("not allowed")
    since = date.today() - timedelta(days=14)
    rows = session.execute(
        select(MessFeedback.meal, func.avg(MessFeedback.rating), func.count()).where(MessFeedback.mess_id == mid, MessFeedback.day >= since).group_by(MessFeedback.meal)
    ).all()  # fmt: skip
    comments = session.scalars(
        select(MessFeedback)
        .where(
            MessFeedback.mess_id == mid,
            MessFeedback.day >= since,
            MessFeedback.comment.is_not(None),
        )
        .order_by(MessFeedback.day.desc())
        .limit(30)
    ).all()
    return {"since": since.isoformat(),
            "meals": [{"meal": m, "average": round(float(a), 2), "count": c} for m, a, c in rows],
            "comments": [{"day": c.day.isoformat(), "meal": c.meal, "rating": c.rating, "comment": c.comment} for c in comments]}  # fmt: skip


def ask_rebate(
    session: Session,
    who: Principal,
    *,
    from_day: date,
    to_day: date,
    reason: str,
    today: date | None = None,
) -> MessRebate:
    _which(session, who, None)
    today = today or date.today()
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    days = (to_day - from_day).days + 1
    if days < MIN_DAYS:
        raise MessError(f"a rebate is for at least {MIN_DAYS} days away in a row")
    if days > 60 or from_day < today - timedelta(days=7):
        raise MessError("ask within a week of coming back, and for at most 60 days")
    if not 5 <= len((reason or "").strip()) <= 200:
        raise MessError("say where you were or why")
    for r in session.scalars(
        select(MessRebate).where(
            MessRebate.student_id == who.id, MessRebate.status.in_(("requested", "approved"))
        )
    ):
        if from_day <= r.to_day and to_day >= r.from_day:
            raise MessError("these days overlap another rebate request")
    r = MessRebate(
        student_id=who.id,
        from_day=from_day,
        to_day=to_day,
        days=days,
        amount=days * RATE,
        reason=reason.strip(),
    )
    session.add(r)
    session.flush()
    return r


def _rdict(session: Session, r: MessRebate) -> dict:
    s = session.get(Student, r.student_id)
    return {"id": r.id, "from_day": r.from_day.isoformat(), "to_day": r.to_day.isoformat(), "days": r.days, "amount": r.amount,
            "reason": r.reason, "status": r.status, "note": r.note, "student": s.full_name, "registration_no": s.registration_no}  # fmt: skip


def rebates(session: Session, who: Principal) -> list[dict]:
    stmt = select(MessRebate).order_by(MessRebate.id.desc()).limit(100)
    if who.kind == "student":
        return [
            _rdict(session, r) for r in session.scalars(stmt.where(MessRebate.student_id == who.id))
        ]
    return [
        _rdict(session, r)
        for r in session.scalars(stmt)
        if manages(who, mess_of(session, r.student_id) or -1)
    ]


def decide_rebate(
    session: Session, who: Principal, rebate_id: int, approve: bool, note: str | None
) -> MessRebate:
    r = session.get(MessRebate, rebate_id)
    if r is None or not manages(who, mess_of(session, r.student_id) or -1):
        raise eng.NotAllowed("not found")
    if r.status != "requested":
        raise MessError("already decided")
    if not approve and not (note or "").strip():
        raise MessError("say why it is declined")
    r.status, r.note, r.decided_by_staff_id = (
        ("approved" if approve else "rejected"),
        (note or "").strip()[:200] or None,
        who.id,
    )
    notify.enqueue(session, ("student", r.student_id), "mess.rebate", {"status": r.status, "amount": r.amount if approve else 0}, dedupe=f"rebate:{r.id}:{r.status}")  # fmt: skip
    audit.record(session, actor_kind="staff", actor_key=who.key, action="mess.rebate", object_type="rebate", object_id=r.id, detail={"status": r.status})  # fmt: skip
    session.flush()
    return r


def withdraw_rebate(session: Session, who: Principal, rebate_id: int) -> None:
    r = session.get(MessRebate, rebate_id)
    if r is None or who.kind != "student" or r.student_id != who.id:
        raise eng.NotAllowed("not found")
    if r.status != "requested":
        raise MessError("it has already been decided")
    r.status = "withdrawn"
    session.flush()
