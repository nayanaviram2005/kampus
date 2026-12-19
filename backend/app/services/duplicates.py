# ruff: noqa: E501
"""Finds students who may be on the register twice: same name and date of birth, or one mobile number
used by several. A person decides; nothing is merged here. Admin, super admin and tech admin only."""

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Student
from app.security.principal import Principal

ALLOWED = ("admin", "super_admin", "tech_admin")


def _norm(name: str) -> str:
    return " ".join(name.lower().split())


def find(session: Session, who: Principal) -> dict:
    if who.kind != "staff" or not who.has_role(*ALLOWED):
        raise eng.NotAllowed("not allowed")
    rows = session.scalars(select(Student).where(Student.status != "withdrawn")).all() if hasattr(Student, "status") else session.scalars(select(Student)).all()
    same_person, same_phone = defaultdict(list), defaultdict(list)
    for s in rows:
        same_person[(_norm(s.full_name), s.date_of_birth)].append(s)
        same_phone[s.mobile].append(s)
    brief = lambda s: {"registration_no": s.registration_no, "name": s.full_name, "mobile": s.mobile}  # noqa: E731
    out = {
        "same_name_and_birth_date": [{"name": k[0], "born": k[1].isoformat(), "students": [brief(s) for s in v]} for k, v in same_person.items() if len(v) > 1],
        "shared_mobile": [{"mobile": k, "students": [brief(s) for s in v]} for k, v in same_phone.items() if len(v) > 1],
    }
    audit.record(session, actor_kind="staff", actor_key=who.key, action="duplicates.checked", object_type="student", object_id="*", detail={"groups": len(out["same_name_and_birth_date"]) + len(out["shared_mobile"])})
    return out
