# ruff: noqa: E501
"""Delegation: a role holder lends one of their roles to a colleague for up to 30 days (leave, travel).
The loan copies the scope of the lender's own role (their department, hostel...), starts today or
later, ends by itself, cannot be passed on, and either side can end it early. Sensitive roles (admin,
principal, counsellor, health...) can never be lent. Every loan is audited and the colleague is told."""

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Delegation, Staff, StaffRole
from app.notify import service as notify
from app.security.principal import Principal, RoleScope
from app.services.qol import QolError

LENDABLE = ("hod", "proctor", "warden", "clerk", "accounts", "librarian", "mess_manager", "exam_cell", "placement", "estates", "stores", "hr_officer", "research", "alumni", "activities", "vice_principal")
MAX_DAYS = 30


def _staff(who: Principal) -> None:
    if who.kind != "staff":
        raise eng.NotAllowed("staff only")


def active_scopes(session: Session, staff_id: int) -> list[RoleScope]:
    today = date.today()
    rows = session.scalars(select(Delegation).where(Delegation.to_staff_id == staff_id, Delegation.revoked.is_(False), Delegation.starts_on <= today, Delegation.ends_on >= today))
    return [RoleScope(d.role, d.hostel_id, d.department_id, d.gate_id, d.mess_id) for d in rows]


def _d(session: Session, d: Delegation) -> dict:
    a, b = session.get(Staff, d.from_staff_id), session.get(Staff, d.to_staff_id)
    live = not d.revoked and d.starts_on <= date.today() <= d.ends_on
    return {"id": d.id, "role": d.role, "from": a.full_name, "from_code": a.staff_code, "to": b.full_name, "to_code": b.staff_code, "starts_on": d.starts_on.isoformat(), "ends_on": d.ends_on.isoformat(), "revoked": d.revoked, "live": live}


def lendable(session: Session, who: Principal) -> list[dict]:
    """The lender's own roles that may be lent."""
    _staff(who)
    rows = session.scalars(select(StaffRole).where(StaffRole.staff_id == who.id, StaffRole.role.in_(LENDABLE)).order_by(StaffRole.role))
    return [{"role_id": r.id, "role": r.role, "scope": {k: getattr(r, k) for k in ("hostel_id", "department_id", "gate_id", "mess_id") if getattr(r, k) is not None}} for r in rows]


def lend(session: Session, who: Principal, role_id: int, to_code: str, starts_on: date | None, ends_on: date, on_behalf_of: str | None = None) -> dict:
    _staff(who)
    src = session.get(StaffRole, role_id)
    if src is None:
        raise QolError("not found")
    lender_id = who.id
    if on_behalf_of:
        if not who.has_role("admin", "super_admin"):
            raise eng.NotAllowed("only an admin can lend on someone's behalf")
        lender = session.scalar(select(Staff).where(Staff.staff_code == on_behalf_of.strip()))
        if lender is None:
            raise QolError("not found")
        lender_id = lender.id
    if src.staff_id != lender_id:
        raise eng.NotAllowed("you can lend only your own roles")
    if src.role not in LENDABLE:
        raise QolError("this role cannot be lent")
    to = session.scalar(select(Staff).where(Staff.staff_code == (to_code or "").strip()))
    if to is None or to.status != "active":
        raise QolError("choose an active colleague")
    if to.id == lender_id:
        raise QolError("you cannot lend a role to yourself")
    start = starts_on or date.today()
    if start < date.today():
        raise QolError("the loan cannot start in the past")
    if ends_on < start or (ends_on - start).days >= MAX_DAYS:
        raise QolError(f"a loan lasts at most {MAX_DAYS} days")
    clash = session.scalar(select(Delegation.id).where(Delegation.source_role_id == src.id, Delegation.revoked.is_(False), Delegation.ends_on >= start, Delegation.starts_on <= ends_on))
    if clash:
        raise QolError("this role is already lent for some of those days")
    d = Delegation(from_staff_id=lender_id, to_staff_id=to.id, source_role_id=src.id, role=src.role, hostel_id=src.hostel_id, department_id=src.department_id, gate_id=src.gate_id, mess_id=src.mess_id, starts_on=start, ends_on=ends_on, created_by_staff_id=who.id)
    session.add(d)
    session.flush()
    lender = session.get(Staff, lender_id)
    notify.enqueue(session, ("staff", to.id), "section.update", {"what": "A role has been lent to you", "status": src.role, "note": f"From {lender.full_name}, {start:%d %b} to {ends_on:%d %b}"}, dedupe=f"deleg:{d.id}")
    audit.record(session, actor_kind="staff", actor_key=who.key, action="delegation.created", object_type="delegation", object_id=str(d.id), detail={"role": src.role, "to": to.staff_code})
    return _d(session, d)


def mine(session: Session, who: Principal) -> dict:
    _staff(who)
    out = session.scalars(select(Delegation).where(Delegation.from_staff_id == who.id, Delegation.ends_on >= date.today() - timedelta(days=30)).order_by(Delegation.id.desc()))
    inc = session.scalars(select(Delegation).where(Delegation.to_staff_id == who.id, Delegation.ends_on >= date.today() - timedelta(days=30)).order_by(Delegation.id.desc()))
    return {"lent": [_d(session, d) for d in out], "received": [_d(session, d) for d in inc]}


def all_live(session: Session, who: Principal) -> list[dict]:
    if who.kind != "staff" or not who.has_role("principal", "vice_principal", "admin", "super_admin", "hr_officer"):
        raise eng.NotAllowed("not allowed")
    rows = session.scalars(select(Delegation).where(Delegation.revoked.is_(False), Delegation.ends_on >= date.today()).order_by(Delegation.starts_on))
    return [_d(session, d) for d in rows]


def revoke(session: Session, who: Principal, did: int) -> dict:
    _staff(who)
    d = session.get(Delegation, did)
    if d is None:
        raise QolError("not found")
    if who.id not in (d.from_staff_id, d.to_staff_id) and not who.has_role("admin", "super_admin"):
        raise eng.NotAllowed("not allowed")
    if d.revoked or d.ends_on < date.today():
        raise QolError("this loan has already ended")
    d.revoked = True
    audit.record(session, actor_kind="staff", actor_key=who.key, action="delegation.revoked", object_type="delegation", object_id=str(d.id), detail={})
    return _d(session, d)
