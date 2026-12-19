# ruff: noqa: E501
"""The weekly timetable, and messages from a teacher to the class (cancelled, moved, material)."""

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import ClassNotice, Staff, Student, Subject, Teaching, TimetableSlot
from app.models import Section as _Section  # noqa: F401
from app.notify import service as notify
from app.security.principal import Principal
from app.services import academics as ac

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
KINDS = ("notice", "cancelled", "rescheduled", "material")


class TimetableError(eng.EngineError):
    pass


def set_slots(session: Session, who: Principal, teaching_id: int, slots: list[dict]) -> list[dict]:
    t = ac._teaching(session, who, teaching_id)  # noqa: SLF001
    seen = set()
    for s in slots:
        wd, p = int(s.get("weekday", -1)), int(s.get("period", 0))
        if not (0 <= wd <= 5 and 1 <= p <= 10) or (wd, p) in seen:
            raise TimetableError("each slot needs a weekday (Mon-Sat) and a period from 1 to 10")
        seen.add((wd, p))
    for wd, p in seen:
        clash = session.scalars(
            select(TimetableSlot)
            .join(Teaching, Teaching.id == TimetableSlot.teaching_id)
            .where(TimetableSlot.weekday == wd, TimetableSlot.period == p, Teaching.id != t.id)
            .where(
                (Teaching.section_id == t.section_id)
                | (Teaching.faculty_staff_id == t.faculty_staff_id)
            )
        ).first()
        if clash is not None:
            raise TimetableError(
                f"{DAYS[wd]} period {p} is already taken for this section or teacher"
            )
    for old in session.scalars(select(TimetableSlot).where(TimetableSlot.teaching_id == t.id)):
        session.delete(old)
    session.flush()
    for s in slots:
        session.add(TimetableSlot(teaching_id=t.id, weekday=int(s["weekday"]),
                                  period=int(s["period"]), room=(s.get("room") or None)))  # fmt: skip
    audit.record(session, actor_kind="staff", actor_key=who.key, action="timetable.set",
                 object_type="teaching", object_id=t.id, detail={"slots": len(slots)})  # fmt: skip
    session.flush()
    return [{"weekday": wd, "period": p} for wd, p in sorted(seen)]


def _cancel_map(session: Session, teaching_ids: list[int], start: date, end: date) -> dict:
    rows = session.scalars(
        select(ClassNotice).where(
            ClassNotice.teaching_id.in_(teaching_ids), ClassNotice.on_date.between(start, end),
            ClassNotice.kind.in_(("cancelled", "rescheduled")),
        )
    )  # fmt: skip
    return {(n.teaching_id, n.on_date): n for n in rows}


def week(session: Session, who: Principal, start: date | None = None) -> dict:
    """The next seven days of classes for a student (their section) or a teacher."""
    start = start or date.today()
    end = start + timedelta(days=6)
    if who.kind == "student":
        stu = session.get(Student, who.id)
        tids = list(
            session.scalars(select(Teaching.id).where(Teaching.section_id == stu.section_id))
        )
    else:
        tids = list(session.scalars(select(Teaching.id).where(Teaching.faculty_staff_id == who.id)))
    slots = session.scalars(select(TimetableSlot).where(TimetableSlot.teaching_id.in_(tids))).all()
    cancels = _cancel_map(session, tids, start, end) if tids else {}
    from app.services import substitution

    cover = {(c.teaching_id, c.on_date, c.period): c for c in substitution.covers(session, start, end, tids=tids)} if tids else {}
    duty = substitution.covers(session, start, end, substitute_id=who.id) if who.kind == "staff" else []
    cache: dict[int, tuple] = {}

    def info(tid: int):
        if tid not in cache:
            t = session.get(Teaching, tid)
            cache[tid] = (
                session.get(Subject, t.subject_id),
                session.get(Staff, t.faculty_staff_id),
                t,
            )
        return cache[tid]

    days = []
    for i in range(7):
        d = start + timedelta(days=i)
        if d.weekday() == 6:
            continue
        items = []
        for s in sorted((x for x in slots if x.weekday == d.weekday()), key=lambda x: x.period):
            subj, fac, t = info(s.teaching_id)
            n = cancels.get((s.teaching_id, d))
            c = cover.get((s.teaching_id, d, s.period))
            items.append({
                "period": s.period, "subject": subj.name, "code": subj.code, "teaching_id": t.id,
                "faculty": session.get(Staff, c.substitute_staff_id).full_name if c else fac.full_name,
                "room": s.room, "cancelled": bool(n and n.kind == "cancelled"),
                "moved": bool(n and n.kind == "rescheduled"), "note": n.title if n else None,
                "substitute": bool(c), "covering_for": fac.full_name if c and who.kind == "student" else None,
            })  # fmt: skip
        for c in duty:  # classes this teacher covers for someone else
            if c.on_date != d:
                continue
            slot = session.scalar(select(TimetableSlot).where(TimetableSlot.teaching_id == c.teaching_id, TimetableSlot.weekday == d.weekday(), TimetableSlot.period == c.period))
            subj, fac, t = info(c.teaching_id)
            items.append({"period": c.period, "subject": subj.name, "code": subj.code, "teaching_id": t.id, "faculty": who.key, "room": slot.room if slot else None, "cancelled": False, "moved": False, "note": f"Cover for {fac.full_name}", "substitute": True, "covering_for": fac.full_name})
        items.sort(key=lambda x: x["period"])
        days.append({"date": d.isoformat(), "weekday": DAYS[d.weekday()], "classes": items})
    return {"days": days}


def post_notice(
    session: Session, who: Principal, teaching_id: int, *, kind: str, title: str, body: str,
    on_date: date | None,
) -> ClassNotice:  # fmt: skip
    t = ac._teaching(session, who, teaching_id)  # noqa: SLF001
    title, body = title.strip(), (body or "").strip()
    if kind not in KINDS or not 4 <= len(title) <= 140:
        raise TimetableError("choose a kind and write a title")
    if kind in ("cancelled", "rescheduled") and on_date is None:
        raise TimetableError("say which day's class it is about")
    n = ClassNotice(teaching_id=t.id, kind=kind, title=title, body=body[:2000], on_date=on_date,
                    created_by_staff_id=who.id)  # fmt: skip
    session.add(n)
    session.flush()
    subj = session.get(Subject, t.subject_id)
    for s in ac._roster(session, t.section_id):  # noqa: SLF001
        notify.enqueue(session, ("student", s.id), "class.notice",
                       {"subject": subj.name, "title": title[:100]}, dedupe=f"classnotice:{n.id}:{s.id}")  # fmt: skip
    return n


def notices(session: Session, who: Principal, teaching_id: int | None = None) -> list[dict]:
    if who.kind == "student":
        stu = session.get(Student, who.id)
        tids = list(
            session.scalars(select(Teaching.id).where(Teaching.section_id == stu.section_id))
        )
    elif teaching_id is not None:
        tids = [ac._teaching(session, who, teaching_id).id]  # noqa: SLF001
    else:
        tids = list(session.scalars(select(Teaching.id).where(Teaching.faculty_staff_id == who.id)))
    if teaching_id is not None and who.kind == "student" and teaching_id not in tids:
        raise eng.NotAllowed("not found")
    stmt = select(ClassNotice).where(ClassNotice.teaching_id.in_(tids))
    if teaching_id is not None:
        stmt = stmt.where(ClassNotice.teaching_id == teaching_id)
    out = []
    for n in session.scalars(stmt.order_by(ClassNotice.id.desc()).limit(60)):
        t = session.get(Teaching, n.teaching_id)
        out.append({"id": n.id, "teaching_id": n.teaching_id, "subject": session.get(Subject, t.subject_id).name,
                    "kind": n.kind, "title": n.title, "body": n.body,
                    "on_date": n.on_date.isoformat() if n.on_date else None,
                    "at": n.created_at.isoformat()})  # fmt: skip
    return out
