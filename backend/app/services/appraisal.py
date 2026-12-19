# ruff: noqa: E501
"""Yearly staff self-appraisal: draft, submit, review by a senior (never yourself)."""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Appraisal, Publication, Staff
from app.notify import service as notify
from app.security.principal import Principal
from app.services.qol import QolError


def _reviewer(who: Principal) -> bool:
    return who.kind == "staff" and who.has_role("hod", "principal", "vice_principal", "hr_officer", "admin", "super_admin")


def _d(session: Session, a: Appraisal, by: bool = False) -> dict:
    pubs = session.scalar(select(func.count()).select_from(Publication).where(Publication.staff_id == a.staff_id, Publication.year == a.year, Publication.status == "verified"))
    out = {"id": a.id, "year": a.year, "achievements": a.achievements, "goals": a.goals, "status": a.status, "rating": a.rating, "remark": a.remark, "verified_publications": pubs}
    if by:
        s = session.get(Staff, a.staff_id)
        out.update(staff_code=s.staff_code, name=s.full_name)
    return out


def mine(session: Session, who: Principal, year: int | None = None) -> dict:
    if who.kind != "staff":
        raise eng.NotAllowed("staff only")
    year = year or date.today().year
    a = session.scalar(select(Appraisal).where(Appraisal.staff_id == who.id, Appraisal.year == year))
    if a is None:
        a = Appraisal(staff_id=who.id, year=year)
        session.add(a)
        session.flush()
    return _d(session, a)


def save(session: Session, who: Principal, year: int, achievements: str, goals: str, submit: bool) -> dict:
    a = session.scalar(select(Appraisal).where(Appraisal.staff_id == who.id, Appraisal.year == year)) if who.kind == "staff" else None
    if who.kind != "staff":
        raise eng.NotAllowed("staff only")
    if not 2000 <= year <= date.today().year:
        raise QolError("choose this year or an earlier one")
    if a is None:
        a = Appraisal(staff_id=who.id, year=year)
        session.add(a)
    if a.status != "draft":
        raise QolError("this appraisal has been submitted and can no longer be changed")
    a.achievements, a.goals = (achievements or "").strip()[:4000], (goals or "").strip()[:2000]
    if submit:
        if len(a.achievements) < 20 or not a.goals:
            raise QolError("describe your achievements (a few lines) and your goals before submitting")
        a.status = "submitted"
        audit.record(session, actor_kind="staff", actor_key=who.key, action="appraisal.submitted", object_type="appraisal", object_id=f"{who.key}:{year}", detail={})
    session.flush()
    return _d(session, a)


def waiting(session: Session, who: Principal) -> list[dict]:
    """Submitted appraisals this reviewer may rate: a HoD sees their department, others see all."""
    if not _reviewer(who):
        raise eng.NotAllowed("not allowed")
    out = []
    depts = {s.department_id for s in who.scopes if s.role == "hod"}
    wide = who.has_role("principal", "vice_principal", "hr_officer", "admin", "super_admin")
    for a in session.scalars(select(Appraisal).where(Appraisal.status == "submitted").order_by(Appraisal.id)):
        s = session.get(Staff, a.staff_id)
        if a.staff_id != who.id and (wide or s.department_id in depts):
            out.append(_d(session, a, by=True))
    return out


def review(session: Session, who: Principal, appraisal_id: int, rating: int, remark: str) -> dict:
    if not _reviewer(who):
        raise eng.NotAllowed("not allowed")
    a = session.get(Appraisal, appraisal_id)
    if a is None or a.status != "submitted" or a.id not in {x["id"] for x in waiting(session, who)}:
        raise eng.NotAllowed("not found")
    if not 1 <= rating <= 5 or not (remark or "").strip():
        raise QolError("a rating from 1 to 5 and a short remark")
    a.status, a.rating, a.remark, a.reviewer_staff_id = "reviewed", rating, remark.strip()[:500], who.id
    notify.enqueue(session, ("staff", a.staff_id), "section.update", {"what": f"Appraisal {a.year}", "status": "reviewed", "note": f"Rating {rating}/5"}, dedupe=f"appraisal:{a.id}")
    audit.record(session, actor_kind="staff", actor_key=who.key, action="appraisal.reviewed", object_type="appraisal", object_id=str(a.id), detail={"rating": rating})
    return _d(session, a, by=True)
