# ruff: noqa: E501
"""Disciplinary records and the local guardian.

Discipline: wardens, proctors and leadership record a warning, fine, suspension or other action with a
reason. A fine becomes a charge the student pays at Accounts. The student sees only their own records
and can appeal once; the principal, vice principal, grievance cell and admins decide the appeal. A
revoked action cancels an unpaid fine. Every write is audited and the student is told.

Local guardian: the student keeps one person in town; wardens, proctors, health, principals and admins
may read it for an emergency, and each read is audited."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import DisciplinaryAction, LocalGuardian, SectionCharge, Staff, Student
from app.notify import service as notify
from app.security.principal import Principal
from app.services import charges
from app.services.qol import QolError

RECORD = ("warden", "proctor", "principal", "vice_principal", "admin", "super_admin")
DECIDE = ("principal", "vice_principal", "grievance", "admin", "super_admin")
SEE = (*RECORD, "grievance")
EMERGENCY = ("warden", "proctor", "health", "principal", "vice_principal", "admin", "super_admin")
KINDS = ("warning", "fine", "suspension", "other")


def _staff(who: Principal, *roles: str) -> None:
    if who.kind != "staff" or not who.has_role(*roles):
        raise eng.NotAllowed("not allowed")


def _student(session: Session, reg: str) -> Student:
    s = session.scalar(select(Student).where(Student.registration_no == reg.strip()))
    if s is None:
        raise QolError("not found")
    return s


def _d(session: Session, d: DisciplinaryAction, reg: str | None = None) -> dict:
    by = session.get(Staff, d.recorded_by_staff_id)
    return {
        "id": d.id, "registration_no": reg, "kind": d.kind, "reason": d.reason, "fine_amount": d.fine_amount,
        "until": d.until.isoformat() if d.until else None, "status": d.status, "decision_note": d.decision_note,
        "recorded_by": by.full_name if by else None, "on": d.created_at.date().isoformat() if d.created_at else None,
    }  # fmt: skip


def record(session: Session, who: Principal, reg: str, kind: str, reason: str, fine_amount: int = 0, until: date | None = None) -> dict:
    _staff(who, *RECORD)
    s = _student(session, reg)
    reason = (reason or "").strip()
    if kind not in KINDS or len(reason) < 10:
        raise QolError("choose a kind and give a reason of at least 10 characters")
    if kind == "fine" and not 1 <= fine_amount <= 50000:
        raise QolError("a fine is Rs 1 to 50,000")
    if kind != "fine":
        fine_amount = 0
    if until is not None and until < date.today():
        raise QolError("the end date is in the past")
    d = DisciplinaryAction(student_id=s.id, kind=kind, reason=reason[:400], fine_amount=fine_amount, until=until, recorded_by_staff_id=who.id)
    session.add(d)
    session.flush()
    if fine_amount:
        c = charges.create(session, s, section="welfare", kind="fine", description=f"Fine: {reason[:120]}", lines=[{"label": "Disciplinary fine", "amount": fine_amount}], return_path="/discipline", source_type="discipline", source_id=d.id)
        d.charge_id = c.id
    notify.enqueue(session, ("student", s.id), "section.update", {"what": "A disciplinary record was added", "status": kind, "note": "Open Discipline to read it or appeal"}, dedupe=f"disc:{d.id}")
    audit.record(session, actor_kind="staff", actor_key=who.key, action="discipline.recorded", object_type="discipline", object_id=str(d.id), detail={"kind": kind, "student": s.registration_no})
    return _d(session, d, s.registration_no)


def active_suspension(session: Session, student_id: int) -> bool:
    """True while an unrevoked suspension is in force (no end date means until it is revoked)."""
    rows = session.scalars(select(DisciplinaryAction).where(DisciplinaryAction.student_id == student_id, DisciplinaryAction.kind == "suspension", DisciplinaryAction.status.in_(("active", "appealed", "closed"))))
    return any(r.until is None or r.until >= date.today() for r in rows)


def mine(session: Session, who: Principal) -> list[dict]:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    return [_d(session, d) for d in session.scalars(select(DisciplinaryAction).where(DisciplinaryAction.student_id == who.id).order_by(DisciplinaryAction.id.desc()))]


def of_student(session: Session, who: Principal, reg: str) -> list[dict]:
    _staff(who, *SEE)
    s = _student(session, reg)
    audit.record(session, actor_kind="staff", actor_key=who.key, action="discipline.viewed", object_type="student", object_id=s.registration_no, detail={})
    return [_d(session, d, s.registration_no) for d in session.scalars(select(DisciplinaryAction).where(DisciplinaryAction.student_id == s.id).order_by(DisciplinaryAction.id.desc()))]


def appeal(session: Session, who: Principal, did: int, why: str) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    d = session.get(DisciplinaryAction, did)
    if d is None or d.student_id != who.id:
        raise QolError("not found")
    if d.status != "active":
        raise QolError("this action can no longer be appealed")
    if len((why or "").strip()) < 10:
        raise QolError("say why, in at least 10 characters")
    d.status, d.decision_note = "appealed", why.strip()[:400]
    audit.record(session, actor_kind="student", actor_key=who.key, action="discipline.appealed", object_type="discipline", object_id=str(d.id), detail={})
    return _d(session, d)


def appeals(session: Session, who: Principal) -> list[dict]:
    _staff(who, *DECIDE)
    rows = session.execute(select(DisciplinaryAction, Student).join(Student, Student.id == DisciplinaryAction.student_id).where(DisciplinaryAction.status == "appealed").order_by(DisciplinaryAction.id))
    return [{**_d(session, d, s.registration_no), "student": s.full_name, "appeal": d.decision_note} for d, s in rows if d.recorded_by_staff_id != who.id]


def decide(session: Session, who: Principal, did: int, outcome: str, note: str) -> dict:
    _staff(who, *DECIDE)
    d = session.get(DisciplinaryAction, did)
    if d is None:
        raise QolError("not found")
    if d.status != "appealed":
        raise QolError("there is no appeal to decide")
    if d.recorded_by_staff_id == who.id:
        raise eng.NotAllowed("the person who recorded the action cannot decide its appeal")
    if outcome not in ("revoke", "uphold") or len((note or "").strip()) < 5:
        raise QolError("choose revoke or uphold and write a note")
    d.status = "revoked" if outcome == "revoke" else "closed"
    d.decision_note = note.strip()[:400]
    if outcome == "revoke" and d.charge_id:
        c = session.get(SectionCharge, d.charge_id)
        if c is not None and c.status == "awaiting":
            c.status = "cancelled"
    notify.enqueue(session, ("student", d.student_id), "section.update", {"what": "Your discipline appeal was decided", "status": d.status, "note": d.decision_note}, dedupe=f"disc-dec:{d.id}")
    audit.record(session, actor_kind="staff", actor_key=who.key, action=f"discipline.{outcome}", object_type="discipline", object_id=str(d.id), detail={})
    return _d(session, d)


# ---------------------------------------------------------------- local guardian


def guardian_get(session: Session, who: Principal) -> dict | None:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    g = session.scalar(select(LocalGuardian).where(LocalGuardian.student_id == who.id))
    return _g(g)


def _g(g: LocalGuardian | None) -> dict | None:
    return None if g is None else {"full_name": g.full_name, "mobile": g.mobile, "relation": g.relation, "address": g.address}


def guardian_set(session: Session, who: Principal, name: str, mobile: str, relation: str, address: str) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    mobile = "".join(ch for ch in mobile if ch.isdigit())[-10:]
    name, relation, address = name.strip(), relation.strip(), address.strip()
    if not name or not relation or len(mobile) != 10 or len(address) < 8:
        raise QolError("give a name, relation, a 10-digit mobile and an address")
    g = session.scalar(select(LocalGuardian).where(LocalGuardian.student_id == who.id))
    if g is None:
        g = LocalGuardian(student_id=who.id, full_name=name, mobile=mobile, relation=relation[:30], address=address[:300])
        session.add(g)
    else:
        g.full_name, g.mobile, g.relation, g.address = name, mobile, relation[:30], address[:300]
    session.flush()
    return _g(g)


def guardian_for(session: Session, who: Principal, reg: str) -> dict | None:
    _staff(who, *EMERGENCY)
    s = _student(session, reg)
    audit.record(session, actor_kind="staff", actor_key=who.key, action="local_guardian.viewed", object_type="student", object_id=s.registration_no, detail={})
    return _g(session.scalar(select(LocalGuardian).where(LocalGuardian.student_id == s.id)))
