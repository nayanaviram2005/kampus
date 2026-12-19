from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_session, settled_principal
from app.engine import requests as eng
from app.security.principal import Principal
from app.services import academics as svc

router = APIRouter(tags=["academics"])
_WHO, _DB = Depends(settled_principal), Depends(get_session, scope="function")


def _http(exc: eng.EngineError) -> HTTPException:
    return HTTPException(
        404 if str(exc) == "not found" else 403 if isinstance(exc, eng.NotAllowed) else 422,
        str(exc),
    )


def _run(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except eng.EngineError as exc:
        raise _http(exc) from None


class SubjectIn(BaseModel):
    code: str = Field(max_length=12)
    name: str = Field(max_length=120)
    branch_id: int
    semester: int = Field(ge=1, le=8)
    credits: int = Field(default=3, ge=0, le=10)


class TeachingIn(BaseModel):
    subject_id: int
    section_id: int
    faculty_code: str = Field(max_length=20)


class AttendanceIn(BaseModel):
    day: date
    period: int = Field(ge=1, le=10)
    topic: str | None = Field(default=None, max_length=160)
    absent: list[str] = Field(default_factory=list, max_length=500)
    leave: list[str] = Field(default_factory=list, max_length=500)


class CsvAttendanceIn(BaseModel):
    day: date
    period: int = Field(ge=1, le=10)
    csv: str = Field(max_length=200_000)


class ComponentIn(BaseModel):
    name: str = Field(max_length=40)
    kind: str = Field(max_length=8)
    max_marks: int = Field(ge=1, le=200)


class MarksIn(BaseModel):
    entries: dict[str, float | None] = Field(max_length=500)
    reason: str | None = Field(default=None, max_length=300)


class CsvMarksIn(BaseModel):
    csv: str = Field(max_length=200_000)
    reason: str | None = Field(default=None, max_length=300)


@router.get("/api/academics/setup")
def setup(who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(svc.setup_lists, session, who)


@router.post("/api/academics/subjects")
def add_subject(body: SubjectIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    s = _run(svc.create_subject, session, who, **body.model_dump())
    return {"id": s.id}


@router.post("/api/academics/teachings")
def assign(body: TeachingIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    t = _run(svc.assign_teaching, session, who, **body.model_dump())
    return {"id": t.id}


@router.get("/api/academics/teachings")
def teachings(who: Principal = _WHO, session: Session = _DB) -> list[dict]:
    return svc.my_teachings(session, who)


@router.get("/api/academics/teachings/{teaching_id}/sheet")
def sheet(teaching_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(svc.roster_sheet, session, who, teaching_id)


@router.get("/api/academics/teachings/{teaching_id}/log")
def log(teaching_id: int, who: Principal = _WHO, session: Session = _DB) -> list[dict]:
    return _run(svc.session_log, session, who, teaching_id)


@router.post("/api/academics/teachings/{teaching_id}/attendance")
def attendance(
    teaching_id: int, body: AttendanceIn, who: Principal = _WHO, session: Session = _DB
) -> dict:
    statuses = {r.strip().upper(): "L" for r in body.leave}
    statuses.update({r.strip().upper(): "A" for r in body.absent})
    return _run(svc.mark_attendance, session, who, teaching_id, body.day, body.period,
                statuses, body.topic, default="P")  # fmt: skip


@router.post("/api/academics/teachings/{teaching_id}/attendance/csv")
def attendance_csv(
    teaching_id: int, body: CsvAttendanceIn, who: Principal = _WHO, session: Session = _DB
) -> dict:
    return _run(svc.attendance_from_csv, session, who, teaching_id, body.day, body.period,
                body.csv.encode())  # fmt: skip


@router.get("/api/academics/teachings/{teaching_id}/components")
def components(teaching_id: int, who: Principal = _WHO, session: Session = _DB) -> list[dict]:
    return _run(svc.components_for, session, who, teaching_id)


@router.post("/api/academics/teachings/{teaching_id}/components")
def add_component(
    teaching_id: int, body: ComponentIn, who: Principal = _WHO, session: Session = _DB
) -> dict:
    c = _run(svc.add_component, session, who, teaching_id, body.name, body.kind, body.max_marks)
    return {"id": c.id}


@router.get("/api/academics/components/{component_id}")
def component(component_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(svc.component_sheet, session, who, component_id)


@router.post("/api/academics/components/{component_id}/marks")
def marks(component_id: int, body: MarksIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(svc.enter_marks, session, who, component_id, body.entries, body.reason)


@router.post("/api/academics/components/{component_id}/marks/csv")
def marks_csv(
    component_id: int, body: CsvMarksIn, who: Principal = _WHO, session: Session = _DB
) -> dict:
    return _run(svc.marks_from_csv, session, who, component_id, body.csv.encode(), body.reason)


@router.post("/api/academics/components/{component_id}/publish")
def publish(component_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(svc.publish, session, who, component_id)


@router.get("/api/me/attendance")
def my_attendance(who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(svc.my_attendance, session, who)


@router.get("/api/me/marks")
def my_marks(who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(svc.my_marks, session, who)
