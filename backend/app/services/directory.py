# ruff: noqa: E501
"""A staff directory: who to ask. Name, post, department and the college email only; never a
personal mobile number or date of birth."""

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Department, Staff


def search(session: Session, q: str = "", department: str = "", limit: int = 40) -> list[dict]:
    stmt = select(Staff, Department).outerjoin(Department, Department.id == Staff.department_id).where(Staff.status == "active")
    q = (q or "").strip()[:60]
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Staff.full_name.ilike(like), Staff.designation.ilike(like), Department.name.ilike(like)))
    if department:
        stmt = stmt.where(Department.code == department.upper()[:10])
    rows = session.execute(stmt.order_by(Staff.full_name).limit(min(limit, 100)))
    return [
        {"name": s.full_name, "designation": s.designation, "department": d.name if d else None, "email": s.email}
        for s, d in rows
    ]


def departments(session: Session) -> list[dict]:
    return [{"code": d.code, "name": d.name} for d in session.scalars(select(Department).order_by(Department.name))]
