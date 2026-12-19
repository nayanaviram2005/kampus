# ruff: noqa: E501
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_session, settled_principal
from app.engine import requests as eng
from app.security.principal import Principal
from app.services import assignments as asg
from app.services import calendar_feed, exams, timetable

router = APIRouter(tags=["learning"])
_WHO, _DB = Depends(settled_principal), Depends(get_session, scope="function")


def _run(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except eng.EngineError as exc:
        code = 404 if str(exc) == "not found" else 403 if isinstance(exc, eng.NotAllowed) else 422
        raise HTTPException(code, str(exc)) from None


class SlotsIn(BaseModel):
    slots: list[dict] = Field(max_length=60)


class ClassNoticeIn(BaseModel):
    kind: str = Field(max_length=12)
    title: str = Field(max_length=140)
    body: str = Field(default="", max_length=2000)
    on_date: date | None = None


class AssignmentIn(BaseModel):
    title: str = Field(max_length=140)
    description: str = Field(default="", max_length=4000)
    due_at: datetime
    max_marks: int = Field(default=10, ge=1, le=200)
    allow_late: bool = False


class SubmitIn(BaseModel):
    answer: str = Field(default="", max_length=8000)
    link: str | None = Field(default=None, max_length=300)


class GradeIn(BaseModel):
    registration_no: str = Field(max_length=10)
    marks: float
    feedback: str | None = Field(default=None, max_length=500)


class ExamIn(BaseModel):
    name: str = Field(max_length=80)
    kind: str = Field(max_length=8)
    branch_id: int
    semester: int = Field(ge=1, le=8)
    reg_closes: date | None = None
    min_attendance: int = Field(default=75, ge=0, le=100)


class PaperIn(BaseModel):
    subject_id: int
    day: date
    start: str = Field(max_length=5)
    minutes: int = Field(default=180, ge=30, le=300)
    venue: str | None = Field(default=None, max_length=60)


class StatusIn(BaseModel):
    status: str = Field(max_length=8)


class OverrideIn(BaseModel):
    registration_no: str = Field(max_length=10)
    note: str = Field(max_length=300)


# ---- timetable and class notices
@router.get("/api/timetable")
def week(start: date | None = None, who: Principal = _WHO, session: Session = _DB) -> dict:
    return timetable.week(session, who, start)


@router.post("/api/academics/teachings/{teaching_id}/timetable")
def set_slots(
    teaching_id: int, body: SlotsIn, who: Principal = _WHO, session: Session = _DB
) -> list[dict]:
    return _run(timetable.set_slots, session, who, teaching_id, body.slots)


@router.get("/api/class-notices")
def class_notices(
    teaching_id: int | None = None, who: Principal = _WHO, session: Session = _DB
) -> list[dict]:
    return _run(timetable.notices, session, who, teaching_id)


@router.post("/api/academics/teachings/{teaching_id}/notices")
def post_class_notice(
    teaching_id: int, body: ClassNoticeIn, who: Principal = _WHO, session: Session = _DB
) -> dict:
    n = _run(timetable.post_notice, session, who, teaching_id, **body.model_dump())
    return {"id": n.id}


# ---- assignments
@router.get("/api/assignments")
def my_assignments(who: Principal = _WHO, session: Session = _DB) -> list[dict]:
    return _run(asg.my_assignments, session, who)


@router.get("/api/academics/teachings/{teaching_id}/assignments")
def teacher_assignments(
    teaching_id: int, who: Principal = _WHO, session: Session = _DB
) -> list[dict]:
    return _run(asg.teacher_list, session, who, teaching_id)


@router.post("/api/academics/teachings/{teaching_id}/assignments")
def create_assignment(
    teaching_id: int, body: AssignmentIn, who: Principal = _WHO, session: Session = _DB
) -> dict:
    a = _run(asg.create, session, who, teaching_id, **body.model_dump())
    return {"id": a.id}


@router.post("/api/assignments/{assignment_id}/submit")
def submit(
    assignment_id: int, body: SubmitIn, who: Principal = _WHO, session: Session = _DB
) -> dict:
    s = _run(asg.submit, session, who, assignment_id, answer=body.answer, link=body.link)
    return {"late": s.late}


@router.get("/api/assignments/{assignment_id}/submissions")
def submissions(assignment_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(asg.submissions, session, who, assignment_id)


@router.post("/api/assignments/{assignment_id}/grade")
def grade(assignment_id: int, body: GradeIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(
        asg.grade, session, who, assignment_id, body.registration_no, body.marks, body.feedback
    )


# ---- exams
@router.get("/api/exams")
def my_exams(who: Principal = _WHO, session: Session = _DB) -> list[dict]:
    return _run(exams.my_exams, session, who)


@router.post("/api/exams/{exam_id}/register")
def register(exam_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    r = _run(exams.register, session, who, exam_id)
    return {"status": r.status, "reason": r.reason}


@router.get("/api/exams/{exam_id}/hall-ticket")
def hall_ticket(exam_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(exams.hall_ticket, session, who, exam_id)


@router.get("/api/exams/verify/{code}")
def verify_ticket(code: str, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(exams.verify_ticket, session, code)


@router.get("/api/me/results")
def my_results(who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(exams.my_results, session, who)


@router.get("/api/exam-admin")
def exam_list(who: Principal = _WHO, session: Session = _DB) -> list[dict]:
    return exams.list_exams(session, who)


@router.post("/api/exam-admin")
def exam_create(body: ExamIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"id": _run(exams.create_exam, session, who, **body.model_dump()).id}


@router.get("/api/exam-admin/{exam_id}")
def exam_detail(exam_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(exams.registrations, session, who, exam_id)


@router.post("/api/exam-admin/{exam_id}/papers")
def exam_paper(exam_id: int, body: PaperIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"id": _run(exams.add_paper, session, who, exam_id, **body.model_dump()).id}


@router.post("/api/exam-admin/{exam_id}/status")
def exam_status(
    exam_id: int, body: StatusIn, who: Principal = _WHO, session: Session = _DB
) -> dict:
    return {"status": _run(exams.set_status, session, who, exam_id, body.status).status}


@router.post("/api/exam-admin/{exam_id}/override")
def exam_override(
    exam_id: int, body: OverrideIn, who: Principal = _WHO, session: Session = _DB
) -> dict:
    return _run(exams.override, session, who, exam_id, body.registration_no, body.note)


# ---- calendar
@router.get("/api/calendar")
def calendar(who: Principal = _WHO, session: Session = _DB) -> list[dict]:
    return _run(calendar_feed.upcoming, session, who)
