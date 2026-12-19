"""Synthetic campus activity for demos: a couple of months of complaints in every stage, with
some rooms that keep having the same fault. Dev only. Run after the main seed:

    python -m app.seed.activity            (about 150 complaints)
    python -m app.seed.activity --n 400
"""

import argparse
import random
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.engine import requests as eng
from app.models import Bed, BedAllotment, Request, Room, Staff, StaffRole, Student
from app.security.principal import Principal
from app.services import complaints
from app.services.auth import _principal_for_staff
from app.workflows import complaint as wf

SLA_HOURS = {"submitted": 4, "assigned": 24, "in_progress": 72, "reopened": 4}
WEIGHTS = {"electrical": 28, "plumbing": 20, "cleaning": 14, "internet": 14, "carpentry": 8,
           "mess": 6, "safety": 4, "other": 6}  # fmt: skip
TEXT = {
    "electrical": "The fan and the light in the room stop working at random since last week.",
    "plumbing": "The tap in the bathroom is leaking and the floor stays wet all day long.",
    "cleaning": "The corridor and the washroom on our floor have not been cleaned for days.",
    "internet": "The wifi in our block keeps dropping and most pages do not load at all.",
    "carpentry": "The cupboard door is broken and the study table is wobbling badly now.",
    "mess": "The food quality in the mess has dropped and the plates are not clean enough.",
    "safety": "The corridor light near the stairs is out and it is completely dark at night.",
    "other": "The window latch in our room is broken and the glass does not close properly.",
}


def seed_activity(session: Session, n: int = 150, *, seed: int = 7) -> dict:
    if settings.app_env != "dev":
        raise RuntimeError("demo activity is for the dev environment only")
    rng = random.Random(seed)  # noqa: S311
    now = datetime.now(UTC)

    rows = session.execute(
        select(Student, Room.id)
        .join(BedAllotment, BedAllotment.student_id == Student.id)
        .join(Bed, Bed.id == BedAllotment.bed_id)
        .join(Room, Room.id == Bed.room_id)
        .where(BedAllotment.to_date.is_(None), Student.academic_status == "active")
    ).all()
    if not rows:
        raise RuntimeError("no hostel residents: run `python -m app.seed` first")
    by_room: dict[int, list[Student]] = {}
    for stu, room_id in rows:
        by_room.setdefault(room_id, []).append(stu)
    rooms = sorted(by_room)
    problem_rooms = rng.sample(rooms, min(12, len(rooms)))

    admin = session.scalars(
        select(Staff).join(StaffRole).where(StaffRole.role == "admin").limit(1)
    ).first()
    techs = session.scalars(
        select(Staff)
        .join(StaffRole)
        .where(StaffRole.role == "technician", Staff.status == "active")
    ).all()
    manager = _principal_for_staff(session, admin.id)

    made = 0
    for _ in range(n):
        room = rng.choice(problem_rooms) if rng.random() < 0.35 else rng.choice(rooms)
        student = rng.choice(by_room[room])
        category = rng.choices(list(WEIGHTS), list(WEIGHTS.values()))[0]
        age = timedelta(hours=rng.uniform(2, 60 * 24))
        who = Principal("student", student.id, student.registration_no)
        req, duplicate = complaints.file_complaint(
            session, who, category=category, description=TEXT[category]
        )
        if duplicate or req.status != "submitted":
            continue
        made += 1
        # Old complaints are almost all closed; only recent ones are still in flight.
        mix = [22, 16, 16, 10, 36] if age < timedelta(days=4) else [1, 1, 2, 1, 95]
        fate = rng.choices(["submitted", "assigned", "in_progress", "resolved", "closed"], mix)[0]
        tech = None
        if fate != "submitted":
            trade = wf.CATEGORIES[category]
            pool = [
                t for t in techs if trade is None or any(r.trade == trade for r in t.roles)
            ] or techs
            tech = rng.choice(pool)
            complaints.assign(session, manager, req, tech.staff_code)
        tp = _principal_for_staff(session, tech.id) if tech else None
        if fate in ("in_progress", "resolved", "closed"):
            eng.transition(session, req.id, "start", tp)
        if fate in ("resolved", "closed"):
            eng.transition(session, req.id, "resolve", tp, note="Fixed and tested.")
        if fate == "closed":
            eng.transition(session, req.id, "confirm", who)
        session.flush()

        # Move the whole history into the past.
        created = now - age
        values: dict = {"created_at": created}
        req = session.get(Request, req.id)
        if req.closed_at:
            took = timedelta(hours=min(rng.lognormvariate(3.0, 0.8), age.total_seconds() / 3600))
            values["closed_at"] = created + took
            if took > timedelta(hours=SLA_HOURS["in_progress"]):
                values["sla_breached_at"] = created + timedelta(hours=SLA_HOURS["in_progress"])
        else:
            values["sla_due_at"] = created + timedelta(hours=SLA_HOURS.get(req.status, 24))
            if values["sla_due_at"] < now:
                values["escalation_level"] = min(3, int((now - values["sla_due_at"]).days / 2))
        session.execute(update(Request).where(Request.id == req.id).values(**values))
    session.flush()
    return {"complaints": made}


if __name__ == "__main__":  # pragma: no cover
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=150)
    args = parser.parse_args()
    with SessionLocal() as s:
        print(seed_activity(s, args.n))
        s.commit()
