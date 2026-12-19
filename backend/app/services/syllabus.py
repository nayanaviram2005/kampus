# ruff: noqa: E501
"""Syllabus and course outcomes per subject (read by everyone signed in; written by HoD/exam cell/admin)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import CourseOutcome, Student, Subject, SyllabusUnit
from app.security.principal import Principal
from app.services.qol import QolError


def _may_edit(session: Session, who: Principal, subject: Subject) -> bool:
    if who.kind != "staff":
        return False
    if who.has_role("exam_cell", "principal", "vice_principal", "admin", "super_admin"):
        return True
    from app.models import Branch  # noqa: PLC0415

    branch = session.get(Branch, subject.branch_id)
    return any(s.role == "hod" and s.department_id == branch.department_id for s in who.scopes)


def _subject(session: Session, sid: int) -> Subject:
    s = session.get(Subject, sid)
    if s is None:
        raise QolError("not found")
    return s


def get(session: Session, who: Principal, sid: int) -> dict:
    sub = _subject(session, sid)
    if who.kind == "student":
        me = session.get(Student, who.id)
        if me.branch_id != sub.branch_id:
            raise eng.NotAllowed("not found")
    units = session.scalars(select(SyllabusUnit).where(SyllabusUnit.subject_id == sid).order_by(SyllabusUnit.position))
    cos = session.scalars(select(CourseOutcome).where(CourseOutcome.subject_id == sid).order_by(CourseOutcome.code))
    return {
        "subject": {"id": sub.id, "code": sub.code, "name": sub.name, "credits": sub.credits, "semester": sub.semester},
        "units": [{"position": u.position, "title": u.title, "topics": u.topics, "hours": u.hours} for u in units],
        "outcomes": [{"code": c.code, "text": c.text} for c in cos],
        "can_edit": _may_edit(session, who, sub),
    }


def save(session: Session, who: Principal, sid: int, units: list[dict], outcomes: list[dict]) -> dict:
    sub = _subject(session, sid)
    if not _may_edit(session, who, sub):
        raise eng.NotAllowed("not allowed")
    if len(units) > 20 or len(outcomes) > 10:
        raise QolError("at most 20 units and 10 outcomes")
    clean_u = []
    for i, u in enumerate(units, 1):
        title = (u.get("title") or "").strip()
        hours = int(u.get("hours") or 0)
        if not title or not 0 <= hours <= 60:
            raise QolError(f"unit {i}: a title and 0 to 60 hours")
        clean_u.append((i, title[:160], (u.get("topics") or "").strip()[:2000], hours))
    codes = set()
    clean_c = []
    for c in outcomes:
        code, text = (c.get("code") or "").strip().upper(), (c.get("text") or "").strip()
        if not code.startswith("CO") or not text or code in codes:
            raise QolError("each outcome needs a unique code like CO1 and some text")
        codes.add(code)
        clean_c.append((code[:8], text[:300]))
    for row in session.scalars(select(SyllabusUnit).where(SyllabusUnit.subject_id == sid)):
        session.delete(row)
    for row in session.scalars(select(CourseOutcome).where(CourseOutcome.subject_id == sid)):
        session.delete(row)
    session.flush()
    session.add_all(SyllabusUnit(subject_id=sid, position=p, title=t, topics=tp, hours=h) for p, t, tp, h in clean_u)
    session.add_all(CourseOutcome(subject_id=sid, code=c, text=t) for c, t in clean_c)
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="syllabus.saved", object_type="subject", object_id=str(sid), detail={"units": len(clean_u)})
    return get(session, who, sid)
