# ruff: noqa: E501
"""Alumni: a register kept by the alumni cell, and a mentor list students can browse."""

import csv
import io
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import AlumniRecord
from app.security.principal import Principal
from app.services.qol import QolError


def _may(who: Principal) -> None:
    if not who.has_role("alumni", "principal", "admin", "super_admin"):
        raise eng.NotAllowed("not allowed")


def _d(a: AlumniRecord, full: bool) -> dict:
    out = {"id": a.id, "name": a.full_name, "grad_year": a.grad_year, "branch": a.branch_code, "company": a.company, "role": a.role, "city": a.city, "mentor": a.mentor, "topics": a.topics}
    if full:
        out["email"] = a.email
    return out


def add(session: Session, who: Principal, *, full_name: str, grad_year: int, branch_code: str, company: str | None, role: str | None, city: str | None, email: str | None, mentor: bool, topics: list[str]) -> dict:
    _may(who)
    if not full_name.strip() or not 1990 <= grad_year <= date.today().year + 1 or not branch_code.strip():
        raise QolError("give a name, a graduation year and a branch")
    if email and "@" not in email:
        raise QolError("that email does not look right")
    a = AlumniRecord(full_name=full_name.strip()[:120], grad_year=grad_year, branch_code=branch_code.strip().upper()[:10], company=company, role=role, city=city, email=email, mentor=mentor, topics=[t.strip()[:40] for t in topics if t.strip()][:8])
    session.add(a)
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="alumni.added", object_type="alumni", object_id=str(a.id), detail={})
    return _d(a, True)


def search(session: Session, who: Principal, q: str = "", branch: str = "", year: int | None = None, mentors_only: bool = False) -> list[dict]:
    full = who.kind == "staff" and who.has_role("alumni", "principal", "admin", "super_admin")
    stmt = select(AlumniRecord).order_by(AlumniRecord.grad_year.desc(), AlumniRecord.full_name).limit(100)
    if not full:
        mentors_only = True  # students and other staff see only people who agreed to mentor, without contact details
    if mentors_only:
        stmt = stmt.where(AlumniRecord.mentor)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(AlumniRecord.full_name.ilike(like), AlumniRecord.company.ilike(like), AlumniRecord.city.ilike(like), AlumniRecord.role.ilike(like)))
    if branch:
        stmt = stmt.where(AlumniRecord.branch_code == branch.upper())
    if year:
        stmt = stmt.where(AlumniRecord.grad_year == year)
    return [_d(a, full) for a in session.scalars(stmt)]


def csv_export(session: Session, who: Principal) -> str:
    _may(who)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["name", "grad_year", "branch", "company", "role", "city", "email", "mentor"])
    for a in session.scalars(select(AlumniRecord).order_by(AlumniRecord.grad_year, AlumniRecord.full_name)):
        w.writerow([a.full_name, a.grad_year, a.branch_code, a.company or "", a.role or "", a.city or "", a.email or "", "yes" if a.mentor else ""])
    return buf.getvalue()
