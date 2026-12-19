# ruff: noqa: E501
"""Exam seating plans and invigilation rosters."""

from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import (
    ExamPaper,
    ExamRegistration,
    ExamSchedule,
    ExamSeat,
    InvigilationDuty,
    Staff,
    StaffRole,
    Student,
    Subject,
)
from app.notify import service as notify
from app.security.principal import Principal
from app.services.qol import QolError


def _may(who: Principal) -> None:
    if not who.has_role("exam_cell", "admin", "super_admin", "principal", "vice_principal"):
        raise eng.NotAllowed("not allowed")


def _paper(session: Session, paper_id: int) -> tuple[ExamPaper, ExamSchedule]:
    p = session.get(ExamPaper, paper_id)
    if p is None:
        raise QolError("not found")
    return p, session.get(ExamSchedule, p.exam_id)


def _window(p: ExamPaper) -> tuple[datetime, datetime]:
    h, m = p.start.split(":")
    a = datetime(p.day.year, p.day.month, p.day.day, int(h), int(m))
    return a, a + timedelta(minutes=p.minutes)


def _overlapping(session: Session, p: ExamPaper) -> list[ExamPaper]:
    a, b = _window(p)
    out = []
    for o in session.scalars(select(ExamPaper).where(ExamPaper.day == p.day, ExamPaper.id != p.id)):
        oa, ob = _window(o)
        if oa < b and ob > a:
            out.append(o)
    return out


def generate(session: Session, who: Principal, paper_id: int, rooms: list[dict]) -> dict:
    """Seat every registered student, filling rooms in order. Replaces any earlier plan."""
    _may(who)
    p, e = _paper(session, paper_id)
    cleaned = []
    for r in rooms:
        name, cap = str(r.get("name", "")).strip()[:40], r.get("capacity")
        if not name or not isinstance(cap, int) or not 1 <= cap <= 500:
            raise QolError("each room needs a name and a capacity from 1 to 500")
        cleaned.append((name, cap))
    if len({n for n, _ in cleaned}) != len(cleaned):
        raise QolError("a room is listed twice")
    busy = {s.room for o in _overlapping(session, p) for s in session.scalars(select(ExamSeat).where(ExamSeat.paper_id == o.id))}
    for n, _ in cleaned:
        if n in busy:
            raise QolError(f"{n} is already used by another paper at the same time")
    students = list(session.scalars(select(Student).join(ExamRegistration, ExamRegistration.student_id == Student.id).where(ExamRegistration.exam_id == e.id, ExamRegistration.status == "registered").order_by(Student.registration_no)))
    if not students:
        raise QolError("nobody is registered for this exam yet")
    if sum(c for _, c in cleaned) < len(students):
        raise QolError(f"{len(students)} students need seats but the rooms hold {sum(c for _, c in cleaned)}")
    session.execute(delete(ExamSeat).where(ExamSeat.paper_id == p.id))
    session.flush()
    i = 0
    for name, cap in cleaned:
        for seat in range(1, cap + 1):
            if i >= len(students):
                break
            session.add(ExamSeat(paper_id=p.id, student_id=students[i].id, room=name, seat_no=seat))
            i += 1
    session.flush()
    for s in students:
        notify.enqueue(session, ("student", s.id), "section.update", {"what": "Exam seat", "status": "seat allotted", "note": "See your hall ticket for the room and seat."}, dedupe=f"seat:{p.id}:{s.id}:{len(cleaned)}")
    audit.record(session, actor_kind="staff", actor_key=who.key, action="exam.seating", object_type="exam_paper", object_id=str(p.id), detail={"students": len(students), "rooms": len(cleaned)})
    return plan(session, who, paper_id)


def plan(session: Session, who: Principal, paper_id: int) -> dict:
    _may(who)
    p, e = _paper(session, paper_id)
    sub = session.get(Subject, p.subject_id)
    from datetime import date

    from app.models import SupportPlan

    aid = {sid: needs for sid, needs in session.execute(select(SupportPlan.student_id, SupportPlan.needs).where(SupportPlan.valid_until >= date.today()))}
    rooms: dict[str, list] = defaultdict(list)
    for s, st in session.execute(select(ExamSeat, Student).join(Student, Student.id == ExamSeat.student_id).where(ExamSeat.paper_id == p.id).order_by(ExamSeat.room, ExamSeat.seat_no)):
        rooms[s.room].append({"seat": s.seat_no, "registration_no": st.registration_no, "name": st.full_name, "support": aid.get(st.id, [])})
    duties: dict[str, list] = defaultdict(list)
    for d, st in session.execute(select(InvigilationDuty, Staff).join(Staff, Staff.id == InvigilationDuty.staff_id).where(InvigilationDuty.paper_id == p.id)):
        duties[d.room].append({"staff_code": st.staff_code, "name": st.full_name})
    return {"paper_id": p.id, "exam": e.name, "subject": f"{sub.code} {sub.name}", "day": p.day.isoformat(), "start": p.start, "minutes": p.minutes, "rooms": [{"room": r, "students": v, "invigilators": duties.get(r, [])} for r, v in rooms.items()]}


def _clash(session: Session, p: ExamPaper, staff_id: int) -> bool:
    ids = [o.id for o in _overlapping(session, p)] + [p.id]
    return bool(session.scalar(select(func.count()).select_from(InvigilationDuty).where(InvigilationDuty.staff_id == staff_id, InvigilationDuty.paper_id.in_(ids))))


def assign_duty(session: Session, who: Principal, paper_id: int, room: str, staff_code: str) -> dict:
    _may(who)
    p, _ = _paper(session, paper_id)
    if not session.scalar(select(ExamSeat.paper_id).where(ExamSeat.paper_id == p.id, ExamSeat.room == room).limit(1)):
        raise QolError("that room has no students in this paper's seating plan")
    st = session.scalar(select(Staff).where(Staff.staff_code == (staff_code or "").strip(), Staff.status == "active"))
    if st is None:
        raise QolError("no such staff member")
    if _clash(session, p, st.id):
        raise QolError(f"{st.full_name} already has an invigilation duty at that time")
    session.add(InvigilationDuty(paper_id=p.id, room=room, staff_id=st.id))
    session.flush()
    notify.enqueue(session, ("staff", st.id), "section.update", {"what": "Invigilation duty", "status": f"{room}, {p.day} {p.start}", "note": ""}, dedupe=f"duty:{p.id}:{room}:{st.id}")
    audit.record(session, actor_kind="staff", actor_key=who.key, action="exam.duty", object_type="exam_paper", object_id=str(p.id), detail={"room": room, "staff": st.staff_code})
    return plan(session, who, paper_id)


def auto_duties(session: Session, who: Principal, paper_id: int, per_room: int = 2) -> dict:
    """Give each room `per_room` invigilators, choosing teachers with the fewest duties so far."""
    _may(who)
    if not 1 <= per_room <= 4:
        raise QolError("1 to 4 invigilators per room")
    p, _ = _paper(session, paper_id)
    rooms = list(session.scalars(select(ExamSeat.room).where(ExamSeat.paper_id == p.id).distinct().order_by(ExamSeat.room)))
    if not rooms:
        raise QolError("make the seating plan first")
    load = dict(session.execute(select(InvigilationDuty.staff_id, func.count()).group_by(InvigilationDuty.staff_id)).all())
    pool = list(session.scalars(select(Staff).join(StaffRole, StaffRole.staff_id == Staff.id).where(Staff.status == "active", Staff.staff_kind == "teacher", StaffRole.role == "faculty").distinct()))
    for room in rooms:
        have = session.scalar(select(func.count()).select_from(InvigilationDuty).where(InvigilationDuty.paper_id == p.id, InvigilationDuty.room == room)) or 0
        for _ in range(per_room - have):
            cands = sorted((s for s in pool if not _clash(session, p, s.id)), key=lambda s: (load.get(s.id, 0), s.id))
            if not cands:
                raise QolError("not enough free teachers for every room")
            s = cands[0]
            session.add(InvigilationDuty(paper_id=p.id, room=room, staff_id=s.id))
            session.flush()
            load[s.id] = load.get(s.id, 0) + 1
            notify.enqueue(session, ("staff", s.id), "section.update", {"what": "Invigilation duty", "status": f"{room}, {p.day} {p.start}", "note": ""}, dedupe=f"duty:{p.id}:{room}:{s.id}")
    audit.record(session, actor_kind="staff", actor_key=who.key, action="exam.duty_auto", object_type="exam_paper", object_id=str(p.id), detail={"per_room": per_room})
    return plan(session, who, paper_id)


def my_seats(session: Session, who: Principal) -> list[dict]:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    rows = session.execute(select(ExamSeat, ExamPaper, Subject).join(ExamPaper, ExamPaper.id == ExamSeat.paper_id).join(Subject, Subject.id == ExamPaper.subject_id).where(ExamSeat.student_id == who.id).order_by(ExamPaper.day, ExamPaper.start))
    return [{"paper_id": p.id, "subject": s.name, "code": s.code, "day": p.day.isoformat(), "start": p.start, "room": seat.room, "seat": seat.seat_no} for seat, p, s in rows]


def my_duties(session: Session, who: Principal) -> list[dict]:
    if who.kind != "staff":
        raise eng.NotAllowed("staff only")
    rows = session.execute(select(InvigilationDuty, ExamPaper, Subject).join(ExamPaper, ExamPaper.id == InvigilationDuty.paper_id).join(Subject, Subject.id == ExamPaper.subject_id).where(InvigilationDuty.staff_id == who.id).order_by(ExamPaper.day, ExamPaper.start))
    return [{"subject": s.name, "code": s.code, "day": p.day.isoformat(), "start": p.start, "minutes": p.minutes, "room": d.room} for d, p, s in rows]
