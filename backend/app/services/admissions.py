# ruff: noqa: E501
"""Admissions pipeline. Anyone can apply for a branch with their entrance rank; the Admin Office moves
the application through stages (documents checked, offered, waitlisted, admitted, rejected). The
applicant checks progress with the reference and the contact they gave, and can withdraw."""

import csv
import io
import re
import secrets

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Applicant, Branch
from app.security.principal import Principal
from app.services.qol import QolError

CATEGORIES = ("General", "SC", "ST", "OBC", "EWS", "PwD")
STAGES = ("applied", "docs_ok", "waitlisted", "offered", "admitted", "rejected", "withdrawn")
NEXT = {
    "applied": ("docs_ok", "waitlisted", "rejected"),
    "docs_ok": ("offered", "waitlisted", "rejected"),
    "waitlisted": ("offered", "rejected"),
    "offered": ("admitted", "rejected"),
}
_CONTACT = re.compile(r"^(\+?\d[\d\s-]{8,14}\d|[^@\s]+@[^@\s]+\.[^@\s]+)$")


def _desk(who: Principal) -> None:
    if who.kind != "staff" or not who.has_role("clerk", "principal", "vice_principal", "admin", "super_admin"):
        raise eng.NotAllowed("not allowed")


def branches(session: Session) -> list[dict]:
    return [{"code": b.code, "name": b.name} for b in session.scalars(select(Branch).order_by(Branch.code))]


def apply(session: Session, name: str, contact: str, branch_code: str, entrance_rank: int, category: str) -> dict:
    name, contact = (name or "").strip(), (contact or "").strip()
    if len(name) < 2:
        raise QolError("give your name")
    if not _CONTACT.match(contact):
        raise QolError("give a phone number or an email so we can reach you")
    if category not in CATEGORIES:
        raise QolError("choose your category")
    b = session.scalar(select(Branch).where(Branch.code == (branch_code or "").strip().upper()))
    if b is None:
        raise QolError("choose a branch from the list")
    if not 1 <= entrance_rank <= 2_000_000:
        raise QolError("enter your entrance rank")
    dup = session.scalar(select(Applicant.id).where(Applicant.contact == contact, Applicant.branch_id == b.id, Applicant.status.notin_(("rejected", "withdrawn"))))
    if dup:
        raise QolError("you have already applied for this branch")
    a = Applicant(reference="APP-" + secrets.token_hex(3).upper(), name=name[:80], contact=contact[:120], branch_id=b.id, entrance_rank=entrance_rank, category=category)
    session.add(a)
    session.flush()
    return {"reference": a.reference}


def status(session: Session, reference: str, contact: str) -> dict:
    a = session.scalar(select(Applicant).where(Applicant.reference == (reference or "").strip().upper()))
    if a is None or a.contact.lower() != (contact or "").strip().lower():
        raise QolError("no application matches those details")
    b = session.get(Branch, a.branch_id)
    return {"reference": a.reference, "branch": b.name, "status": a.status, "note": a.note}


def withdraw(session: Session, reference: str, contact: str) -> dict:
    a = session.scalar(select(Applicant).where(Applicant.reference == (reference or "").strip().upper()))
    if a is None or a.contact.lower() != (contact or "").strip().lower():
        raise QolError("no application matches those details")
    if a.status in ("admitted", "rejected", "withdrawn"):
        raise QolError("this application can no longer be withdrawn")
    a.status = "withdrawn"
    return {"reference": a.reference, "status": a.status}


def _d(a: Applicant, b: Branch) -> dict:
    return {"id": a.id, "reference": a.reference, "name": a.name, "contact": a.contact, "branch": b.code, "rank": a.entrance_rank, "category": a.category, "status": a.status, "note": a.note, "next": list(NEXT.get(a.status, ()))}


def pipeline(session: Session, who: Principal, status_: str | None = None, branch: str | None = None) -> dict:
    _desk(who)
    counts = dict(session.execute(select(Applicant.status, func.count()).group_by(Applicant.status)).all())
    q = select(Applicant, Branch).join(Branch, Branch.id == Applicant.branch_id).order_by(Applicant.entrance_rank, Applicant.id).limit(300)
    if status_:
        if status_ not in STAGES:
            raise QolError("unknown stage")
        q = q.where(Applicant.status == status_)
    if branch:
        q = q.where(Branch.code == branch.upper())
    return {"counts": {k: counts.get(k, 0) for k in STAGES}, "items": [_d(a, b) for a, b in session.execute(q)]}


def move(session: Session, who: Principal, aid: int, to: str, note: str | None) -> dict:
    _desk(who)
    a = session.get(Applicant, aid)
    if a is None:
        raise QolError("not found")
    if to not in NEXT.get(a.status, ()):
        raise QolError(f"an application that is '{a.status}' cannot move to '{to}'")
    note = (note or "").strip()
    if to == "rejected" and len(note) < 3:
        raise QolError("say why the application is rejected")
    a.status, a.note, a.decided_by_staff_id = to, note[:300] or None, who.id
    audit.record(session, actor_kind="staff", actor_key=who.key, action=f"admission.{to}", object_type="applicant", object_id=a.reference, detail={})
    return _d(a, session.get(Branch, a.branch_id))


def report_csv(session: Session, who: Principal) -> str:
    _desk(who)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["reference", "name", "branch", "rank", "category", "status"])
    for a, b in session.execute(select(Applicant, Branch).join(Branch, Branch.id == Applicant.branch_id).order_by(Branch.code, Applicant.entrance_rank)):
        w.writerow([a.reference, a.name, b.code, a.entrance_rank, a.category, a.status])
    return out.getvalue()
