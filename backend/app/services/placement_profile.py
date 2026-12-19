# ruff: noqa: E501
"""A student's placement profile: skills, links and a short summary that recruiters see through the
placement cell. The student writes and edits it; only the student, the placement cell and the
Principal can read it."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import requests as eng
from app.models import PlacementProfile
from app.security.principal import Principal
from app.services.qol import QolError

CELL = ("placement", "principal", "vice_principal", "admin", "super_admin")


def _link(value: str | None, what: str) -> str | None:
    v = (value or "").strip()
    if not v:
        return None
    if not v.lower().startswith(("http://", "https://")) or len(v) < 10 or " " in v:
        raise QolError(f"{what} must be a full link starting with https://")
    return v[:300]


def _d(p: PlacementProfile | None) -> dict:
    if p is None:
        return {"skills": [], "summary": None, "resume_link": None, "github": None, "linkedin": None}
    return {"skills": list(p.skills), "summary": p.summary, "resume_link": p.resume_link, "github": p.github, "linkedin": p.linkedin}


def mine(session: Session, who: Principal) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    return _d(session.scalar(select(PlacementProfile).where(PlacementProfile.student_id == who.id)))


def save(session: Session, who: Principal, skills: list[str], summary: str | None, resume_link: str | None, github: str | None, linkedin: str | None) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    clean = []
    for s in skills:
        s = (s or "").strip()
        if s and s.lower() not in [c.lower() for c in clean]:
            clean.append(s[:30])
    if len(clean) > 12:
        raise QolError("list up to 12 skills")
    p = session.scalar(select(PlacementProfile).where(PlacementProfile.student_id == who.id))
    if p is None:
        p = PlacementProfile(student_id=who.id)
        session.add(p)
    p.skills, p.summary = clean, (summary or "").strip()[:500] or None
    p.resume_link, p.github, p.linkedin = _link(resume_link, "the resume link"), _link(github, "the GitHub link"), _link(linkedin, "the LinkedIn link")
    session.flush()
    return _d(p)


def for_students(session: Session, ids: list[int]) -> dict[int, dict]:
    rows = session.scalars(select(PlacementProfile).where(PlacementProfile.student_id.in_(ids)))
    return {p.student_id: _d(p) for p in rows}
