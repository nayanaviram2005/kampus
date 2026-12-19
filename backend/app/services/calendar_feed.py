# ruff: noqa: E501
"""One list of what is coming up for a student: classes cancelled, assignments, exams, events."""

from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import requests as eng
from app.models import (
    Assignment,
    ClassNotice,
    ClubFollow,
    ClubPost,
    ExamPaper,
    ExamRegistration,
    Holiday,
    Loan,
    Opportunity,
    Student,
    Subject,
    Submission,
    Teaching,
)
from app.security.principal import Principal
from app.services import exams as ex


def upcoming(session: Session, who: Principal, days: int = 30) -> list[dict]:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    s = session.get(Student, who.id)
    today = date.today()
    end = today + timedelta(days=days)
    out: list[dict] = []

    def add(day: date, kind: str, title: str, when: str | None = None, to: str | None = None):
        out.append({"day": day.isoformat(), "kind": kind, "title": title, "time": when, "to": to})

    for h in session.scalars(select(Holiday).where(Holiday.day.between(today, end))):
        add(h.day, "holiday", h.name)
    tids = list(session.scalars(select(Teaching.id).where(Teaching.section_id == s.section_id)))
    subj = (
        {
            t.id: session.get(Subject, t.subject_id).name
            for t in session.scalars(select(Teaching).where(Teaching.id.in_(tids)))
        }
        if tids
        else {}
    )
    for n in session.scalars(
        select(ClassNotice).where(
            ClassNotice.teaching_id.in_(tids),
            ClassNotice.on_date.between(today, end),
            ClassNotice.kind.in_(("cancelled", "rescheduled")),
        )
    ):
        add(n.on_date, "class", f"{subj[n.teaching_id]}: {n.title}", None, "/timetable")
    lo, hi = datetime.combine(today, time.min, UTC), datetime.combine(end, time.max, UTC)
    done = set(
        session.scalars(select(Submission.assignment_id).where(Submission.student_id == s.id))
    )
    for a in session.scalars(
        select(Assignment).where(
            Assignment.teaching_id.in_(tids), Assignment.due_at.between(lo, hi)
        )
    ):
        if a.id not in done:
            add(
                a.due_at.date(),
                "assignment",
                f"Due: {a.title} ({subj[a.teaching_id]})",
                a.due_at.strftime("%H:%M"),
                "/assignments",
            )
    for reg in session.scalars(
        select(ExamRegistration).where(
            ExamRegistration.student_id == s.id, ExamRegistration.status == "registered"
        )
    ):
        for p in session.scalars(
            select(ExamPaper).where(
                ExamPaper.exam_id == reg.exam_id, ExamPaper.day.between(today, end)
            )
        ):
            add(
                p.day, "exam", f"Exam: {session.get(Subject, p.subject_id).name}", p.start, "/exams"
            )
    follows = list(session.scalars(select(ClubFollow.club_id).where(ClubFollow.student_id == s.id)))
    for p in session.scalars(
        select(ClubPost).where(
            ClubPost.club_id.in_(follows),
            ClubPost.status == "published",
            ClubPost.event_at.between(lo, hi),
        )
    ):
        add(p.event_at.date(), p.kind, p.title, p.event_at.strftime("%H:%M"), "/clubs")
    for ln in session.scalars(
        select(Loan).where(
            Loan.student_id == s.id, Loan.returned_on.is_(None), Loan.due_on.between(today, end)
        )
    ):
        add(ln.due_on, "library", "Library book due", None, "/library")
    for o in session.scalars(
        select(Opportunity).where(
            Opportunity.status == "open", Opportunity.deadline.between(lo, hi)
        )
    ):
        if not o.branch_codes or s.branch.code in o.branch_codes:
            add(
                o.deadline.date(), o.kind, f"Apply by: {o.company} - {o.title}", None, "/placements"
            )
    out.sort(key=lambda x: (x["day"], x["time"] or ""))
    _ = ex
    return out
