# ruff: noqa: E501
"""Exam schedules, registration with eligibility checks, hall tickets and results."""

from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import (
    Branch,
    Component,
    ExamPaper,
    ExamRegistration,
    ExamSchedule,
    ExamSeat,
    Mark,
    Section,
    Staff,
    Student,
    StudentDue,
    Subject,
    Teaching,
)
from app.notify import service as notify
from app.security import qr
from app.security.principal import Principal
from app.services import academics as ac

GRADES = [(90, "O", 10), (80, "E", 9), (70, "A", 8), (60, "B", 7), (50, "C", 6), (40, "D", 5)]


class ExamError(eng.EngineError):
    pass


def _may_manage(session: Session, who: Principal, branch_id: int) -> bool:
    if who.kind != "staff":
        return False
    if who.has_role("admin", "super_admin", "exam_cell"):  # the exam cell runs every branch's exams
        return True
    dept = session.get(Branch, branch_id).department_id
    return any(s.role == "hod" and s.department_id == dept for s in who.scopes)


def _exam(session: Session, who: Principal, exam_id: int) -> ExamSchedule:
    e = session.get(ExamSchedule, exam_id)
    if e is None or not _may_manage(session, who, e.branch_id):
        raise eng.NotAllowed("not found")
    return e


def create_exam(
    session: Session, who: Principal, *, name: str, kind: str, branch_id: int, semester: int,
    reg_closes: date | None, min_attendance: int = 75,
) -> ExamSchedule:  # fmt: skip
    if session.get(Branch, branch_id) is None:
        raise ExamError("no such branch")
    if not _may_manage(session, who, branch_id):
        raise eng.NotAllowed("not allowed")
    if (
        kind not in ("internal", "semester")
        or not 1 <= semester <= 8
        or not 3 <= len(name.strip()) <= 80
    ):
        raise ExamError("give a name, a kind (internal or semester) and a semester from 1 to 8")
    if not 0 <= min_attendance <= 100:
        raise ExamError("attendance minimum must be 0 to 100")
    e = ExamSchedule(name=name.strip(), kind=kind, branch_id=branch_id, semester=semester,
                     reg_closes=reg_closes, min_attendance=min_attendance, created_by_staff_id=who.id)  # fmt: skip
    session.add(e)
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="exam.create",
                 object_type="exam", object_id=e.id)  # fmt: skip
    return e


def add_paper(
    session: Session, who: Principal, exam_id: int, *, subject_id: int, day: date, start: str,
    minutes: int = 180, venue: str | None = None,
) -> ExamPaper:  # fmt: skip
    e = _exam(session, who, exam_id)
    if e.status == "closed":
        raise ExamError("this exam is closed")
    sub = session.get(Subject, subject_id)
    if sub is None or sub.branch_id != e.branch_id or sub.semester != e.semester:
        raise ExamError("that subject is not in this branch and semester")
    try:
        hh, mm = start.split(":")
        assert 0 <= int(hh) < 24 and 0 <= int(mm) < 60 and len(start) == 5  # noqa: S101
    except Exception:  # noqa: BLE001
        raise ExamError("start time must look like 10:00") from None
    if not 30 <= minutes <= 300:
        raise ExamError("duration must be 30 to 300 minutes")
    for p in session.scalars(select(ExamPaper).where(ExamPaper.exam_id == e.id)):
        if p.subject_id == subject_id:
            raise ExamError("this subject already has a paper")
        if p.day == day and p.start == start:
            raise ExamError("another paper is at the same day and time")
    p = ExamPaper(
        exam_id=e.id, subject_id=subject_id, day=day, start=start, minutes=minutes, venue=venue
    )
    session.add(p)
    session.flush()
    return p


def set_status(session: Session, who: Principal, exam_id: int, status: str) -> ExamSchedule:
    e = _exam(session, who, exam_id)
    if status not in ("open", "closed"):
        raise ExamError("status must be open or closed")
    if status == "open":
        if not session.scalar(select(ExamPaper.id).where(ExamPaper.exam_id == e.id).limit(1)):
            raise ExamError("add at least one paper first")
        if e.status != "open":
            for s in eligible_students(session, e):
                notify.enqueue(session, ("student", s.id), "exam.open", {"exam": e.name},
                               dedupe=f"exam-open:{e.id}:{s.id}")  # fmt: skip
    e.status = status
    session.flush()
    return e


def _paper_subjects(session: Session, e: ExamSchedule) -> list[int]:
    return list(session.scalars(select(ExamPaper.subject_id).where(ExamPaper.exam_id == e.id)))


def eligible_students(session: Session, e: ExamSchedule) -> list[Student]:
    subs = _paper_subjects(session, e)
    if not subs:
        return []
    secs = select(Teaching.section_id).where(Teaching.subject_id.in_(subs))
    return list(session.scalars(select(Student).where(Student.section_id.in_(secs),
                                                      Student.academic_status == "active")))  # fmt: skip


def _checks(session: Session, e: ExamSchedule, s: Student) -> list[str]:
    problems = []
    for t in session.scalars(
        select(Teaching).where(Teaching.section_id == s.section_id,
                               Teaching.subject_id.in_(_paper_subjects(session, e)))
    ):  # fmt: skip
        ok, held = ac.standing(session, s.id, t.id)
        if held >= 5 and 100 * ok / held < e.min_attendance:
            name = session.get(Subject, t.subject_id).name
            problems.append(
                f"attendance in {name} is {round(100 * ok / held)}%, below {e.min_attendance}%"
            )
    today = date.today()
    owed = session.scalars(select(StudentDue).where(StudentDue.student_id == s.id)).all()
    late = sum(
        d.amount_due - d.amount_paid
        for d in owed
        if d.amount_paid < d.amount_due and d.due_date < today
    )
    if late > 0:
        problems.append(f"fees of Rs {late} are overdue")
    return problems


def _paper_dicts(session: Session, e: ExamSchedule) -> list[dict]:
    rows = session.scalars(
        select(ExamPaper).where(ExamPaper.exam_id == e.id).order_by(ExamPaper.day, ExamPaper.start)
    )
    return [{"paper_id": p.id, "subject": session.get(Subject, p.subject_id).name, "code": session.get(Subject, p.subject_id).code,
             "day": p.day.isoformat(), "start": p.start, "minutes": p.minutes, "venue": p.venue}
            for p in rows]  # fmt: skip


def my_exams(session: Session, who: Principal) -> list[dict]:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    s = session.get(Student, who.id)
    out = []
    for e in session.scalars(select(ExamSchedule).where(ExamSchedule.status != "draft", ExamSchedule.branch_id == s.branch_id).order_by(ExamSchedule.id.desc())):  # fmt: skip
        if s not in eligible_students(session, e):
            continue
        reg = session.get(ExamRegistration, (e.id, s.id))
        closed = e.status == "closed" or (e.reg_closes is not None and e.reg_closes < date.today())
        out.append({"id": e.id, "name": e.name, "kind": e.kind, "semester": e.semester,
                    "reg_closes": e.reg_closes.isoformat() if e.reg_closes else None,
                    "can_register": not closed and (reg is None or reg.status == "withheld"),
                    "status": reg.status if reg else "not_registered", "reason": reg.reason if reg else None,
                    "papers": _paper_dicts(session, e)})  # fmt: skip
    return out


def register(session: Session, who: Principal, exam_id: int) -> ExamRegistration:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    e = session.get(ExamSchedule, exam_id)
    s = session.get(Student, who.id)
    if e is None or e.status != "open" or s not in eligible_students(session, e):
        raise eng.NotAllowed("not found")
    if e.reg_closes is not None and e.reg_closes < date.today():
        raise ExamError("registration for this exam has closed")
    reg = session.get(ExamRegistration, (e.id, s.id))
    if reg is not None and reg.status == "registered":
        return reg
    problems = _checks(session, e, s)
    status, reason = ("withheld", "; ".join(problems)[:300]) if problems else ("registered", None)
    if reg is None:
        reg = ExamRegistration(exam_id=e.id, student_id=s.id, status=status, reason=reason)
        session.add(reg)
    else:
        reg.status, reg.reason = status, reason
    audit.record(session, actor_kind="student", actor_key=who.key, action="exam.register",
                 object_type="exam", object_id=e.id, detail={"status": status})  # fmt: skip
    session.flush()
    return reg


def override(
    session: Session, who: Principal, exam_id: int, registration_no: str, note: str
) -> dict:
    """The HoD allows a student who was held back (condonation)."""
    e = _exam(session, who, exam_id)
    s = session.scalar(select(Student).where(Student.registration_no == registration_no.strip()))
    reg = session.get(ExamRegistration, (e.id, s.id)) if s else None
    if reg is None:
        raise ExamError("that student has not tried to register")
    if not 5 <= len((note or "").strip()) <= 300:
        raise ExamError("write the reason for allowing this student")
    reg.status, reg.reason, reg.overridden_by_staff_id = (
        "registered",
        f"Allowed: {note.strip()}",
        who.id,
    )
    audit.record(session, actor_kind="staff", actor_key=who.key, action="exam.override",
                 object_type="exam", object_id=e.id, detail={"student": s.registration_no, "note": note.strip()})  # fmt: skip
    notify.enqueue(
        session,
        ("student", s.id),
        "exam.allowed",
        {"exam": e.name},
        dedupe=f"exam-allow:{e.id}:{s.id}",
    )
    session.flush()
    return {"status": "registered"}


def registrations(session: Session, who: Principal, exam_id: int) -> dict:
    e = _exam(session, who, exam_id)
    rows = session.execute(
        select(ExamRegistration, Student).join(Student, Student.id == ExamRegistration.student_id)
        .where(ExamRegistration.exam_id == e.id).order_by(Student.registration_no)
    ).all()  # fmt: skip
    return {"exam": {"id": e.id, "name": e.name, "status": e.status},
            "papers": _paper_dicts(session, e),
            "eligible": len(eligible_students(session, e)),
            "items": [{"registration_no": s.registration_no, "name": s.full_name, "status": r.status, "reason": r.reason}
                      for r, s in rows]}  # fmt: skip


def list_exams(session: Session, who: Principal) -> list[dict]:
    stmt = select(ExamSchedule).order_by(ExamSchedule.id.desc())
    out = []
    for e in session.scalars(stmt.limit(100)):
        if _may_manage(session, who, e.branch_id):
            out.append({"id": e.id, "name": e.name, "kind": e.kind, "semester": e.semester, "status": e.status,
                        "branch": session.get(Branch, e.branch_id).name,
                        "reg_closes": e.reg_closes.isoformat() if e.reg_closes else None})  # fmt: skip
    return out


def hall_ticket(session: Session, who: Principal, exam_id: int) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    e, s = session.get(ExamSchedule, exam_id), session.get(Student, who.id)
    reg = session.get(ExamRegistration, (exam_id, who.id))
    if e is None or reg is None:
        raise eng.NotAllowed("not found")
    if reg.status != "registered":
        raise ExamError(f"your hall ticket is held back: {reg.reason}")
    papers = _paper_dicts(session, e)
    seats = {x.paper_id: x for x in session.scalars(select(ExamSeat).where(ExamSeat.student_id == s.id))}
    for pp in papers:
        seat = seats.get(pp["paper_id"])
        pp["room"], pp["seat"] = (seat.room, seat.seat_no) if seat else (None, None)
    return {"exam": e.name, "kind": e.kind, "semester": e.semester, "student": s.full_name,
            "registration_no": s.registration_no, "branch": s.branch.name, "papers": papers,
            "code": qr.issue_hallticket(e.id, s.registration_no),
            "instructions": ["Carry this ticket and your college ID card.", "Reach the hall 20 minutes early.",
                             "Phones and smart watches are not allowed in the hall."]}  # fmt: skip


def verify_ticket(session: Session, code: str) -> dict:
    try:
        exam_id, reg_no = qr.verify_hallticket(code)
    except qr.BadToken as exc:
        raise ExamError(str(exc)) from None
    s = session.scalar(select(Student).where(Student.registration_no == reg_no))
    reg = session.get(ExamRegistration, (exam_id, s.id)) if s else None
    e = session.get(ExamSchedule, exam_id)
    valid = bool(reg and reg.status == "registered")
    return {"valid": valid, "exam": e.name if e else None, "name": s.full_name if s else None,
            "registration_no": reg_no, "branch": s.branch.name if s else None}  # fmt: skip


def _grade(pct: float) -> tuple[str, int]:
    for floor, letter, pts in GRADES:
        if pct >= floor:
            return letter, pts
    return "F", 0


def my_results(session: Session, who: Principal) -> dict:
    """Published marks added up per subject, with a grade and an indicative SGPA."""
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    s = session.get(Student, who.id)
    by_sem: dict[int, list] = {}
    for t in session.scalars(select(Teaching).where(Teaching.section_id == s.section_id)):
        sub = session.get(Subject, t.subject_id)
        rows = session.execute(
            select(Component, Mark.marks).join(Mark, (Mark.component_id == Component.id) & (Mark.student_id == s.id))
            .where(Component.teaching_id == t.id, Component.status == "published")
        ).all()  # fmt: skip
        sem_rows = [r for r in rows if r[0].kind == "semester"]
        if not sem_rows:
            continue  # a result exists only once the semester paper is published
        got = sum(float(m or 0) for _, m in rows)
        full = sum(c.max_marks for c, _ in rows)
        pct = 100 * got / full if full else 0
        letter, pts = _grade(pct)
        by_sem.setdefault(sub.semester, []).append(
            {
                "code": sub.code,
                "subject": sub.name,
                "credits": sub.credits,
                "marks": round(got, 1),
                "out_of": full,
                "percent": round(pct, 1),
                "grade": letter,
                "points": pts,
            }  # fmt: skip
        )
    sems = []
    for sem, subs in sorted(by_sem.items()):
        cr = sum(x["credits"] for x in subs)
        sems.append({"semester": sem, "subjects": subs,
                     "sgpa": round(sum(x["credits"] * x["points"] for x in subs) / cr, 2) if cr else None,
                     "backlogs": [x["code"] for x in subs if x["grade"] == "F"]})  # fmt: skip
    return {
        "semesters": sems,
        "note": "Indicative, from marks published here. The official result is BPUT's.",
    }


_ = (Section, Staff, datetime)
