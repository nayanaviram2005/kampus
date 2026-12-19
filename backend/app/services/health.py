# ruff: noqa: E501
"""Health centre and counselling: open slots, booking, the clinician's private notes."""

from datetime import UTC, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.engine.calendar import IST
from app.models import HealthSlot, Staff, Student
from app.notify import service as notify
from app.security.principal import Principal
from app.services.qol import QolError

KINDS = ("health", "counselling")


def _clinician(who: Principal) -> None:
    if not who.has_role("health", "admin", "super_admin"):
        raise eng.NotAllowed("not allowed")


def add_slots(session: Session, who: Principal, kind: str, day, start_hour: int, end_hour: int, minutes: int = 15) -> dict:
    _clinician(who)
    if kind not in KINDS or not (6 <= start_hour < end_hour <= 22) or minutes not in (10, 15, 20, 30, 45, 60):
        raise QolError("check the kind, the hours (6 to 22) and the slot length")
    if day < datetime.now(UTC).date():
        raise QolError("that day has passed")
    t = datetime.combine(day, time(start_hour), tzinfo=IST)  # hours are college time
    end = datetime.combine(day, time(end_hour), tzinfo=IST)
    made = 0
    while t + timedelta(minutes=minutes) <= end:
        if not session.scalar(select(HealthSlot.id).where(HealthSlot.kind == kind, HealthSlot.starts_at == t)):
            session.add(HealthSlot(kind=kind, starts_at=t, minutes=minutes, seen_by_staff_id=who.id))
            made += 1
        t += timedelta(minutes=minutes)
    return {"created": made}


def open_slots(session: Session, kind: str, days: int = 7) -> list[dict]:
    now = datetime.now(UTC)
    rows = session.scalars(select(HealthSlot).where(HealthSlot.kind == kind, HealthSlot.status == "open", HealthSlot.starts_at > now, HealthSlot.starts_at < now + timedelta(days=days)).order_by(HealthSlot.starts_at).limit(120))
    return [{"id": s.id, "starts_at": s.starts_at.isoformat(), "minutes": s.minutes} for s in rows]


def _mine_col(who: Principal):
    return HealthSlot.student_id if who.kind == "student" else HealthSlot.staff_id


def book(session: Session, who: Principal, slot_id: int, concern: str) -> dict:
    s = session.get(HealthSlot, slot_id, with_for_update=True)
    if s is None or s.status != "open" or s.starts_at <= datetime.now(UTC):
        raise QolError("that slot is not available; pick another")
    if session.scalar(select(func.count()).select_from(HealthSlot).where(_mine_col(who) == who.id, HealthSlot.kind == s.kind, HealthSlot.status == "booked", HealthSlot.starts_at > datetime.now(UTC))):
        raise QolError("you already have an upcoming appointment of this kind; cancel it to book another")
    s.status, s.concern = "booked", (concern or "").strip()[:300] or None
    if who.kind == "student":
        s.student_id = who.id
    else:
        s.staff_id = who.id
    audit.record(session, actor_kind=who.kind, actor_key=who.key, action="health.booked", object_type="health_slot", object_id=str(s.id), detail={"kind": s.kind})
    return _mine_d(s)


def _mine_d(s: HealthSlot) -> dict:
    # the patient never gets the clinician's note back; only rest advice
    return {"id": s.id, "kind": s.kind, "starts_at": s.starts_at.isoformat(), "minutes": s.minutes, "status": s.status, "concern": s.concern, "rest_days": s.rest_days}


def mine(session: Session, who: Principal) -> list[dict]:
    return [_mine_d(s) for s in session.scalars(select(HealthSlot).where(_mine_col(who) == who.id).order_by(HealthSlot.starts_at.desc()).limit(30))]


def cancel(session: Session, who: Principal, slot_id: int) -> dict:
    s = session.get(HealthSlot, slot_id)
    if s is None or s.status != "booked" or (s.student_id if who.kind == "student" else s.staff_id) != who.id:
        raise QolError("not found")
    s.status, s.student_id, s.staff_id, s.concern = "open", None, None, None
    return _mine_d(s)


def today(session: Session, who: Principal, day=None) -> list[dict]:
    _clinician(who)
    a = datetime.combine(day or datetime.now(IST).date(), time(0), tzinfo=IST)
    out = []
    for s in session.scalars(select(HealthSlot).where(HealthSlot.starts_at >= a, HealthSlot.starts_at < a + timedelta(days=1), HealthSlot.status.in_(("booked", "done", "no_show"))).order_by(HealthSlot.starts_at)):
        p = session.get(Student, s.student_id) if s.student_id else session.get(Staff, s.staff_id)
        out.append({**_mine_d(s), "note": s.note, "patient": p.full_name, "patient_key": getattr(p, "registration_no", None) or p.staff_code})
    return out


def record(session: Session, who: Principal, slot_id: int, outcome: str, note: str, rest_days: int) -> dict:
    _clinician(who)
    s = session.get(HealthSlot, slot_id)
    if s is None or s.status != "booked":
        raise QolError("not found")
    if outcome not in ("done", "no_show") or not 0 <= rest_days <= 14:
        raise QolError("outcome is done or no_show; rest days 0 to 14")
    s.status, s.note, s.rest_days, s.seen_by_staff_id = outcome, (note or "").strip() or None, rest_days if outcome == "done" else 0, who.id
    if s.student_id and s.kind == "health" and s.rest_days:
        notify.enqueue(session, ("student", s.student_id), "section.update", {"what": "Health centre", "status": f"rest advised for {s.rest_days} day(s)", "note": "You can show this when you apply for medical leave."}, dedupe=f"health:{s.id}")
    audit.record(session, actor_kind="staff", actor_key=who.key, action="health.recorded", object_type="health_slot", object_id=str(s.id), detail={"outcome": outcome})
    return {**_mine_d(s), "note": s.note}
