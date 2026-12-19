# ruff: noqa: E501
"""A read-only window for a parent. The student opens it, can see who has it, and can close it."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import ParentLink, Student, StudentDue
from app.security.principal import Principal
from app.services import academics as ac
from app.services.qol import QolError

MAX_ACTIVE = 3


def _h(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def create(session: Session, who: Principal, label: str, days: int) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    if not 1 <= days <= 180:
        raise QolError("a link lasts 1 to 180 days")
    now = datetime.now(UTC)
    live = session.scalars(select(ParentLink).where(ParentLink.student_id == who.id, ParentLink.revoked_at.is_(None), ParentLink.expires_at > now)).all()
    if len(live) >= MAX_ACTIVE:
        raise QolError(f"you can have {MAX_ACTIVE} open links; close one first")
    raw = secrets.token_urlsafe(32)
    p = ParentLink(student_id=who.id, secret_hash=_h(raw), label=(label or "Parent").strip()[:60] or "Parent", expires_at=now + timedelta(days=days))
    session.add(p)
    session.flush()
    audit.record(session, actor_kind="student", actor_key=who.key, action="parent.link_created", object_type="parent_link", object_id=str(p.id), detail={"days": days})
    return {"id": p.id, "label": p.label, "secret": raw, "expires_at": p.expires_at.isoformat()}  # the secret is shown once


def mine(session: Session, who: Principal) -> list[dict]:
    now = datetime.now(UTC)
    return [{"id": p.id, "label": p.label, "expires_at": p.expires_at.isoformat(), "last_seen_at": p.last_seen_at.isoformat() if p.last_seen_at else None, "active": p.revoked_at is None and p.expires_at > now} for p in session.scalars(select(ParentLink).where(ParentLink.student_id == who.id).order_by(ParentLink.id.desc()).limit(20))]


def revoke(session: Session, who: Principal, pid: int) -> dict:
    p = session.get(ParentLink, pid)
    if p is None or p.student_id != who.id:
        raise QolError("not found")
    p.revoked_at = p.revoked_at or datetime.now(UTC)
    audit.record(session, actor_kind="student", actor_key=who.key, action="parent.link_revoked", object_type="parent_link", object_id=str(p.id), detail={})
    return {"ok": True}


def view(session: Session, secret: str) -> dict:
    p = session.scalar(select(ParentLink).where(ParentLink.secret_hash == _h(secret or "")))
    now = datetime.now(UTC)
    if p is None or p.revoked_at is not None or p.expires_at <= now:
        raise QolError("this link is not valid any more")
    p.last_seen_at = now
    s = session.get(Student, p.student_id)
    att = ac.my_attendance(session, Principal("student", s.id, s.registration_no))
    dues = session.scalars(select(StudentDue).where(StudentDue.student_id == s.id)).all()
    owing = sum(max(d.amount_due - d.amount_paid, 0) for d in dues)
    return {
        "name": s.full_name, "branch": s.branch.name if s.branch else None, "label": p.label,
        "attendance": {"overall": att["overall"], "minimum": att["minimum"], "subjects": [{"subject": x["subject"], "percent": x["percent"], "short": x["short"]} for x in att["subjects"]]},
        "fees_outstanding": owing, "expires_at": p.expires_at.isoformat(),
    }  # marks, health, leave reasons and contact details are never shown here
