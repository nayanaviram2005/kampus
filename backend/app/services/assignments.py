# ruff: noqa: E501
"""Assignments: a teacher sets one, students submit, the teacher marks and gives feedback."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Assignment, Student, Subject, Submission, Teaching
from app.notify import service as notify
from app.security.principal import Principal
from app.services import academics as ac


class AssignmentError(eng.EngineError):
    pass


def create(
    session: Session, who: Principal, teaching_id: int, *, title: str, description: str,
    due_at: datetime, max_marks: int, allow_late: bool,
) -> Assignment:  # fmt: skip
    t = ac._teaching(session, who, teaching_id)  # noqa: SLF001
    title = title.strip()
    if not 4 <= len(title) <= 140 or not 1 <= max_marks <= 200:
        raise AssignmentError("write a title and give maximum marks from 1 to 200")
    if due_at <= datetime.now(UTC):
        raise AssignmentError("the deadline must be in the future")
    a = Assignment(teaching_id=t.id, title=title, description=(description or "").strip()[:4000],
                   due_at=due_at, max_marks=max_marks, allow_late=allow_late, created_by_staff_id=who.id)  # fmt: skip
    session.add(a)
    session.flush()
    subj = session.get(Subject, t.subject_id)
    for s in ac._roster(session, t.section_id):  # noqa: SLF001
        notify.enqueue(session, ("student", s.id), "assignment.new",
                       {"subject": subj.name, "title": title[:80]}, dedupe=f"assign:{a.id}:{s.id}")  # fmt: skip
    audit.record(session, actor_kind="staff", actor_key=who.key, action="assignment.create",
                 object_type="assignment", object_id=a.id)  # fmt: skip
    return a


def _adict(
    session: Session, a: Assignment, mine: Submission | None = None, counts: tuple | None = None
) -> dict:
    t = session.get(Teaching, a.teaching_id)
    now = datetime.now(UTC)
    out = {"id": a.id, "teaching_id": t.id, "subject": session.get(Subject, t.subject_id).name,
           "title": a.title, "description": a.description, "due_at": a.due_at.isoformat(),
           "max_marks": a.max_marks, "allow_late": a.allow_late, "overdue": a.due_at < now,
           "can_submit": a.due_at >= now or a.allow_late}  # fmt: skip
    if mine is not None:
        out["mine"] = {"answer": mine.answer, "link": mine.link, "late": mine.late,
                       "submitted_at": mine.submitted_at.isoformat(), "marks": None if mine.marks is None else float(mine.marks),
                       "feedback": mine.feedback}  # fmt: skip
    if counts is not None:
        out["submitted"], out["graded"], out["roll"] = counts
    return out


def my_assignments(session: Session, who: Principal) -> list[dict]:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    s = session.get(Student, who.id)
    tids = select(Teaching.id).where(Teaching.section_id == s.section_id)
    subs = {
        x.assignment_id: x
        for x in session.scalars(select(Submission).where(Submission.student_id == s.id))
    }
    rows = session.scalars(
        select(Assignment)
        .where(Assignment.teaching_id.in_(tids))
        .order_by(Assignment.due_at.desc())
        .limit(80)
    )
    return [_adict(session, a, subs.get(a.id)) for a in rows]


def teacher_list(session: Session, who: Principal, teaching_id: int) -> list[dict]:
    t = ac._teaching(session, who, teaching_id)  # noqa: SLF001
    roll = len(ac._roster(session, t.section_id))  # noqa: SLF001
    out = []
    for a in session.scalars(
        select(Assignment).where(Assignment.teaching_id == t.id).order_by(Assignment.due_at.desc())
    ):
        subs = session.scalars(select(Submission).where(Submission.assignment_id == a.id)).all()
        out.append(_adict(session, a, None, (len(subs), sum(1 for x in subs if x.graded_at), roll)))
    return out


def submit(
    session: Session, who: Principal, assignment_id: int, *, answer: str, link: str | None
) -> Submission:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    a = session.get(Assignment, assignment_id, with_for_update=True)
    s = session.get(Student, who.id)
    t = session.get(Teaching, a.teaching_id) if a else None
    if a is None or t.section_id != s.section_id:
        raise eng.NotAllowed("not found")
    now = datetime.now(UTC)
    late = a.due_at < now
    if late and not a.allow_late:
        raise AssignmentError("the deadline has passed")
    answer, link = (answer or "").strip(), (link or "").strip() or None
    if not answer and not link:
        raise AssignmentError("write your answer or add a link to your work")
    if link and not link.lower().startswith(("http://", "https://")):
        raise AssignmentError("the link must start with http:// or https://")
    if len(answer) > 8000 or (link and len(link) > 300):
        raise AssignmentError("that is too long")
    sub = session.scalar(
        select(Submission).where(Submission.assignment_id == a.id, Submission.student_id == s.id)
    )
    if sub is not None and sub.graded_at is not None:
        raise AssignmentError("it has already been marked")
    if sub is None:
        sub = Submission(
            assignment_id=a.id,
            student_id=s.id,
            answer=answer,
            link=link,
            submitted_at=now,
            late=late,
        )
        session.add(sub)
    else:
        sub.answer, sub.link, sub.submitted_at, sub.late = answer, link, now, late
    session.flush()
    return sub


def submissions(session: Session, who: Principal, assignment_id: int) -> dict:
    a = session.get(Assignment, assignment_id)
    if a is None:
        raise eng.NotAllowed("not found")
    t = ac._teaching(session, who, a.teaching_id)  # noqa: SLF001
    by = {
        x.student_id: x
        for x in session.scalars(select(Submission).where(Submission.assignment_id == a.id))
    }
    rows = []
    for s in ac._roster(session, t.section_id):  # noqa: SLF001
        x = by.get(s.id)
        rows.append({"registration_no": s.registration_no, "name": s.full_name, "submitted": x is not None,
                     "late": bool(x and x.late), "answer": x.answer if x else None, "link": x.link if x else None,
                     "marks": None if not x or x.marks is None else float(x.marks), "feedback": x.feedback if x else None})  # fmt: skip
    return {**_adict(session, a), "students": rows}


def grade(
    session: Session,
    who: Principal,
    assignment_id: int,
    registration_no: str,
    marks: float,
    feedback: str | None,
) -> dict:
    a = session.get(Assignment, assignment_id)
    if a is None:
        raise eng.NotAllowed("not found")
    t = ac._teaching(session, who, a.teaching_id)  # noqa: SLF001
    s = session.scalar(select(Student).where(Student.registration_no == registration_no))
    sub = (
        session.scalar(
            select(Submission).where(
                Submission.assignment_id == a.id, Submission.student_id == s.id
            )
        )
        if s
        else None
    )
    if sub is None or s.section_id != t.section_id:
        raise AssignmentError("that student has not submitted")
    if not 0 <= marks <= a.max_marks:
        raise AssignmentError(f"marks must be between 0 and {a.max_marks}")
    sub.marks, sub.feedback, sub.graded_at = (
        marks,
        (feedback or "").strip()[:500] or None,
        datetime.now(UTC),
    )
    notify.enqueue(session, ("student", s.id), "assignment.graded", {"title": a.title[:80], "marks": marks, "max": a.max_marks},
                   dedupe=f"grade:{a.id}:{s.id}:{int(datetime.now(UTC).timestamp())}")  # fmt: skip
    session.flush()
    return {"marks": marks}
