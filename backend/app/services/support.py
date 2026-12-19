# ruff: noqa: E501
"""Accessibility support plans. The welfare section records what a student is entitled to (scribe, extra
time, ground-floor room...). The student sees their own plan; the exam cell and hostel see only the
codes (never the private note) so they can arrange seating and rooms; nobody else sees anything."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Student, SupportPlan
from app.notify import service as notify
from app.security.principal import Principal
from app.services.qol import QolError

NEEDS = {
    "scribe": "A scribe for exams",
    "extra_time": "Extra time in exams",
    "ground_floor": "Ground-floor seat or room",
    "large_print": "Large-print papers",
    "rest_breaks": "Short rest breaks",
    "accessible_hostel": "Accessible hostel room",
    "lift_access": "Lift or ramp access",
    "other": "Other (see welfare)",
}
WELFARE = ("grievance", "principal", "admin", "super_admin")
CODES_SEE = ("exam_cell", "warden", *WELFARE)


def _staff(who: Principal, roles: tuple[str, ...]) -> None:
    if who.kind != "staff" or not who.has_role(*roles):
        raise eng.NotAllowed("not allowed")


def _d(s: Student, p: SupportPlan, private: bool) -> dict:
    out = {"registration_no": s.registration_no, "name": s.full_name, "needs": list(p.needs), "labels": [NEEDS[n] for n in p.needs], "valid_until": p.valid_until.isoformat(), "active": p.valid_until >= date.today()}
    if private:
        out["private_note"] = p.private_note
    return out


def set_plan(session: Session, who: Principal, registration_no: str, needs: list[str], valid_until: date, private_note: str | None) -> dict:
    _staff(who, WELFARE)
    s = session.scalar(select(Student).where(Student.registration_no == registration_no))
    if s is None:
        raise QolError("not found")
    needs = sorted(set(needs))
    if not needs or any(n not in NEEDS for n in needs):
        raise QolError("choose the support from the list")
    if valid_until < date.today():
        raise QolError("the plan must run into the future")
    if (valid_until - date.today()).days > 366 * 2:
        raise QolError("review the plan at least every two years")
    p = session.scalar(select(SupportPlan).where(SupportPlan.student_id == s.id))
    if p is None:
        p = SupportPlan(student_id=s.id, set_by_staff_id=who.id, needs=needs, valid_until=valid_until)
        session.add(p)
    p.needs, p.valid_until, p.private_note, p.set_by_staff_id = needs, valid_until, (private_note or "").strip()[:500] or None, who.id
    session.flush()
    notify.enqueue(session, ("student", s.id), "section.update", {"what": "Your support plan", "status": "set", "note": f"Valid until {valid_until:%d %b %Y}"}, dedupe=f"support:{s.id}:{valid_until}")
    audit.record(session, actor_kind="staff", actor_key=who.key, action="support.set", object_type="student", object_id=s.registration_no, detail={"needs": needs})
    return _d(s, p, True)


def end_plan(session: Session, who: Principal, registration_no: str) -> None:
    _staff(who, WELFARE)
    s = session.scalar(select(Student).where(Student.registration_no == registration_no))
    p = session.scalar(select(SupportPlan).where(SupportPlan.student_id == s.id)) if s else None
    if p is None:
        raise QolError("not found")
    session.delete(p)
    audit.record(session, actor_kind="staff", actor_key=who.key, action="support.ended", object_type="student", object_id=registration_no, detail={})


def mine(session: Session, who: Principal) -> dict | None:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    s = session.get(Student, who.id)
    p = session.scalar(select(SupportPlan).where(SupportPlan.student_id == who.id))
    return _d(s, p, False) if p else None


def listing(session: Session, who: Principal) -> list[dict]:
    """Active plans. Welfare sees the notes; the exam cell and wardens see only the codes."""
    _staff(who, CODES_SEE)
    private = who.has_role(*WELFARE)
    rows = session.execute(select(SupportPlan, Student).join(Student, Student.id == SupportPlan.student_id).where(SupportPlan.valid_until >= date.today()).order_by(Student.registration_no))
    return [_d(s, p, private) for p, s in rows]
