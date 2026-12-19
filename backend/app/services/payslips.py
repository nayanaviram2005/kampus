# ruff: noqa: E501
"""Payslips: HR enters each month's figures; a staff member sees only their own.

No money moves here. The college pays salary through its own bank process."""

import csv
import io
import re
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Payslip, Staff
from app.security.principal import Principal
from app.services.qol import QolError

MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _hr(who: Principal) -> bool:
    return who.kind == "staff" and who.has_role("hr_officer", "admin", "super_admin")


def _d(p: Payslip) -> dict:
    return {"id": p.id, "month": p.month, "gross": p.gross, "deductions": p.deductions, "net": p.net}


def mine(session: Session, who: Principal) -> list[dict]:
    if who.kind != "staff":
        raise eng.NotAllowed("staff only")
    return [_d(p) for p in session.scalars(select(Payslip).where(Payslip.staff_id == who.id).order_by(Payslip.month.desc()).limit(36))]


def enter(session: Session, who: Principal, staff_code: str, month: str, gross: int, deductions: dict) -> dict:
    if not _hr(who):
        raise eng.NotAllowed("not allowed")
    s = session.scalar(select(Staff).where(Staff.staff_code == staff_code))
    if s is None:
        raise QolError("not found")
    if s.id == who.id:
        raise eng.NotAllowed("someone else enters your payslip")
    if not MONTH.match(month) or month > date.today().strftime("%Y-%m"):
        raise QolError("choose a month that has begun, like 2026-11")
    clean: dict[str, int] = {}
    for k, v in (deductions or {}).items():
        if not isinstance(v, int) or isinstance(v, bool) or v < 0:
            raise QolError(f"{k}: enter a whole amount")
        clean[str(k).strip()[:30]] = v
    if len(clean) > 10:
        raise QolError("at most 10 deduction lines")
    if gross < 0 or sum(clean.values()) > gross:
        raise QolError("deductions cannot be more than the gross pay")
    p = session.scalar(select(Payslip).where(Payslip.staff_id == s.id, Payslip.month == month))
    corrected = p is not None
    if corrected and not who.has_role("admin", "super_admin"):
        raise QolError("this month is already entered; ask the admin to correct it")
    if p is None:
        p = Payslip(staff_id=s.id, month=month, entered_by_staff_id=who.id)
        session.add(p)
    p.gross, p.deductions, p.net, p.entered_by_staff_id = gross, clean, gross - sum(clean.values()), who.id
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="payslip.corrected" if corrected else "payslip.entered", object_type="staff", object_id=s.staff_code, detail={"month": month})
    return _d(p)


def month_csv(session: Session, who: Principal, month: str) -> str:
    if not _hr(who):
        raise eng.NotAllowed("not allowed")
    if not MONTH.match(month):
        raise QolError("choose a month like 2026-11")
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["staff_code", "name", "month", "gross", "deductions", "net"])
    rows = session.execute(select(Payslip, Staff).join(Staff, Staff.id == Payslip.staff_id).where(Payslip.month == month).order_by(Staff.staff_code))
    for p, s in rows:
        w.writerow([s.staff_code, s.full_name, p.month, p.gross, sum(p.deductions.values()), p.net])
    return out.getvalue()
