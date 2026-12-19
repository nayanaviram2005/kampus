# ruff: noqa: E501
"""Anonymous course feedback. We remember that a student answered, never what they said."""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import (
    Branch,
    FeedbackAnswer,
    FeedbackRound,
    FeedbackSubmission,
    Staff,
    Student,
    Subject,
    Teaching,
)
from app.models import Section as _Sec
from app.security.principal import Principal
from app.services.qol import QolError

MIN_ANSWERS = 5  # below this, results would let people guess who said what


def _manager(session: Session, who: Principal, section_id: int) -> None:
    if who.has_role("admin", "super_admin", "principal", "vice_principal"):
        return
    sec = session.get(_Sec, section_id)
    br = session.get(Branch, sec.branch_id) if sec else None
    if br is None or not any(s.role == "hod" and s.department_id == br.department_id for s in who.scopes):
        raise eng.NotAllowed("not allowed")


def open_round(session: Session, who: Principal, section_id: int, term: str, closes_on: date) -> dict:
    if not session.get(_Sec, section_id):
        raise QolError("no such section")
    _manager(session, who, section_id)
    if closes_on < date.today():
        raise QolError("the closing date has passed")
    if session.scalar(select(FeedbackRound.id).where(FeedbackRound.term == term, FeedbackRound.section_id == section_id)):
        raise QolError("a round for this term and section already exists")
    r = FeedbackRound(term=term.strip()[:10], section_id=section_id, closes_on=closes_on)
    session.add(r)
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="feedback.opened", object_type="feedback_round", object_id=str(r.id), detail={})
    return {"id": r.id, "term": r.term, "closes_on": r.closes_on.isoformat()}


def _teachings(session: Session, section_id: int, term: str) -> list[dict]:
    rows = session.execute(select(Teaching.id, Subject.code, Subject.name, Staff.full_name).join(Subject, Subject.id == Teaching.subject_id).join(Staff, Staff.id == Teaching.faculty_staff_id).where(Teaching.section_id == section_id, Teaching.term == term).order_by(Subject.code)).all()
    return [{"teaching_id": t, "code": c, "subject": n, "faculty": f} for t, c, n, f in rows]


def mine(session: Session, who: Principal) -> list[dict]:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    s = session.get(Student, who.id)
    out = []
    for r in session.scalars(select(FeedbackRound).where(FeedbackRound.section_id == s.section_id, FeedbackRound.closes_on >= date.today())):
        done = session.get(FeedbackSubmission, (r.id, who.id)) is not None
        out.append({"id": r.id, "term": r.term, "closes_on": r.closes_on.isoformat(), "done": done, "teachings": [] if done else _teachings(session, r.section_id, r.term)})
    return out


def submit(session: Session, who: Principal, round_id: int, answers: list[dict]) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    s = session.get(Student, who.id)
    r = session.get(FeedbackRound, round_id)
    if r is None or r.section_id != s.section_id or r.closes_on < date.today():
        raise QolError("not found")
    valid = {t["teaching_id"] for t in _teachings(session, r.section_id, r.term)}
    if not answers or {a.get("teaching_id") for a in answers} != valid:
        raise QolError("rate every course")
    if any(not isinstance(a.get("rating"), int) or not 1 <= a["rating"] <= 5 for a in answers):
        raise QolError("ratings are 1 to 5")
    if session.get(FeedbackSubmission, (r.id, who.id)) is not None:
        raise QolError("you have already answered this round")
    try:
        with session.begin_nested():  # a double tap racing the check above hits the primary key
            session.add(FeedbackSubmission(round_id=r.id, student_id=who.id))
    except IntegrityError:
        raise QolError("you have already answered this round") from None
    for a in answers:
        session.add(FeedbackAnswer(round_id=r.id, teaching_id=a["teaching_id"], rating=a["rating"], comment=(a.get("comment") or "").strip()[:300] or None))
    return {"ok": True}


def results(session: Session, who: Principal, round_id: int) -> dict:
    r = session.get(FeedbackRound, round_id)
    if r is None:
        raise QolError("not found")
    seen_all = True
    try:
        _manager(session, who, r.section_id)
    except eng.NotAllowed:
        seen_all = False
    n_resp = session.scalar(select(func.count()).select_from(FeedbackSubmission).where(FeedbackSubmission.round_id == r.id)) or 0
    items = []
    for t in _teachings(session, r.section_id, r.term):
        if not seen_all:
            tch = session.get(Teaching, t["teaching_id"])
            if who.kind != "staff" or tch.faculty_staff_id != who.id:
                continue  # a teacher sees only their own results
        if n_resp < MIN_ANSWERS:
            items.append({**t, "hidden": True})
            continue
        avg = session.scalar(select(func.avg(FeedbackAnswer.rating)).where(FeedbackAnswer.round_id == r.id, FeedbackAnswer.teaching_id == t["teaching_id"]))
        comments = list(session.scalars(select(FeedbackAnswer.comment).where(FeedbackAnswer.round_id == r.id, FeedbackAnswer.teaching_id == t["teaching_id"], FeedbackAnswer.comment.is_not(None)).limit(30)))
        items.append({**t, "average": round(float(avg or 0), 2), "comments": comments})
    if not seen_all and not items:
        raise eng.NotAllowed("not allowed")
    return {"term": r.term, "responses": n_resp, "minimum": MIN_ANSWERS, "items": items}


def rounds(session: Session, who: Principal) -> list[dict]:
    out = []
    for r in session.scalars(select(FeedbackRound).order_by(FeedbackRound.id.desc()).limit(40)):
        try:
            _manager(session, who, r.section_id)
        except eng.NotAllowed:
            if who.kind != "staff" or not any(t["teaching_id"] for t in _teachings(session, r.section_id, r.term) if session.get(Teaching, t["teaching_id"]).faculty_staff_id == who.id):
                continue
        sec = session.get(_Sec, r.section_id)
        out.append({"id": r.id, "term": r.term, "section_id": r.section_id, "section": f"{session.get(Branch, sec.branch_id).code} {sec.admission_year}{sec.label}", "closes_on": r.closes_on.isoformat()})
    return out
