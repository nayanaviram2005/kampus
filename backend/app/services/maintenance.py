# ruff: noqa: E501
"""Preventive maintenance. The estates office lists recurring jobs (fire extinguishers, water tanks,
lifts) with how often they are due; whoever does one marks it done and the next date rolls forward."""

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import MaintenanceLog, MaintenanceTask, Staff
from app.security.principal import Principal
from app.services.qol import QolError

PLAN = ("estates", "principal", "vice_principal", "admin", "super_admin")
DO = ("estates", "technician", "admin", "super_admin")
SEE = ("estates", "technician", "warden", "principal", "vice_principal", "admin", "super_admin")


def _may(who: Principal, roles: tuple[str, ...]) -> None:
    if who.kind != "staff" or not who.has_role(*roles):
        raise eng.NotAllowed("not allowed")


def _d(t: MaintenanceTask) -> dict:
    late = (date.today() - t.next_due).days
    return {"id": t.id, "name": t.name, "location": t.location, "every_days": t.interval_days, "next_due": t.next_due.isoformat(), "last_done": t.last_done.isoformat() if t.last_done else None, "overdue_days": max(late, 0), "active": t.active}


def create(session: Session, who: Principal, name: str, location: str, interval_days: int, first_due: date | None) -> dict:
    _may(who, PLAN)
    name, location = (name or "").strip(), (location or "").strip()
    if not name or not location:
        raise QolError("name the job and where it is")
    if not 7 <= interval_days <= 730:
        raise QolError("a job repeats every 7 days to 2 years")
    due = first_due or date.today() + timedelta(days=interval_days)
    if due < date.today():
        raise QolError("the first due date cannot be in the past")
    if session.scalar(select(MaintenanceTask.id).where(MaintenanceTask.name == name, MaintenanceTask.location == location, MaintenanceTask.active)):
        raise QolError("this job already exists for that place")
    t = MaintenanceTask(name=name[:100], location=location[:100], interval_days=interval_days, next_due=due, created_by_staff_id=who.id)
    session.add(t)
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="maintenance.created", object_type="maintenance_task", object_id=str(t.id), detail={})
    return _d(t)


def listing(session: Session, who: Principal, only_due: bool = False) -> list[dict]:
    _may(who, SEE)
    q = select(MaintenanceTask).where(MaintenanceTask.active).order_by(MaintenanceTask.next_due).limit(300)
    if only_due:
        q = q.where(MaintenanceTask.next_due <= date.today() + timedelta(days=7))
    return [_d(t) for t in session.scalars(q)]


def done(session: Session, who: Principal, tid: int, done_on: date | None, note: str | None) -> dict:
    _may(who, DO)
    t = session.get(MaintenanceTask, tid)
    if t is None or not t.active:
        raise QolError("not found")
    day = done_on or date.today()
    if day > date.today():
        raise QolError("a job cannot be done in the future")
    if t.last_done and day < t.last_done:
        raise QolError("this job was already recorded as done on a later date")
    session.add(MaintenanceLog(task_id=t.id, done_on=day, note=(note or "").strip()[:300] or None, done_by_staff_id=who.id))
    t.last_done, t.next_due = day, day + timedelta(days=t.interval_days)
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="maintenance.done", object_type="maintenance_task", object_id=str(t.id), detail={})
    return _d(t)


def retire(session: Session, who: Principal, tid: int) -> dict:
    _may(who, PLAN)
    t = session.get(MaintenanceTask, tid)
    if t is None:
        raise QolError("not found")
    t.active = False
    return _d(t)


def history(session: Session, who: Principal, tid: int) -> list[dict]:
    _may(who, SEE)
    rows = session.execute(select(MaintenanceLog, Staff).join(Staff, Staff.id == MaintenanceLog.done_by_staff_id).where(MaintenanceLog.task_id == tid).order_by(MaintenanceLog.done_on.desc(), MaintenanceLog.id.desc()).limit(50))
    return [{"done_on": lg.done_on.isoformat(), "by": s.full_name, "note": lg.note} for lg, s in rows]
