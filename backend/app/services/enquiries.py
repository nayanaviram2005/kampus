# ruff: noqa: E501
"""Admissions and general enquiries from outside the college; the Admin Office answers."""

import re
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Enquiry
from app.security.principal import Principal
from app.services.qol import QolError

TOPICS = ("admission", "fees", "courses", "hostel", "visit", "other")
_CONTACT = re.compile(r"^(\+?\d[\d\s-]{8,14}\d|[^@\s]+@[^@\s]+\.[^@\s]+)$")


def ask(session: Session, name: str, contact: str, topic: str, message: str) -> dict:
    name, contact, message = (name or "").strip(), (contact or "").strip(), (message or "").strip()
    if not name or topic not in TOPICS or len(message) < 10:
        raise QolError("give your name, a topic, and a question of at least a few words")
    if not _CONTACT.match(contact):
        raise QolError("give a phone number or an email so we can reply")
    e = Enquiry(reference="ENQ-" + secrets.token_hex(3).upper(), name=name[:80], contact=contact[:120], topic=topic, message=message[:1000])
    session.add(e)
    session.flush()
    return {"reference": e.reference}


def status(session: Session, reference: str, contact: str) -> dict:
    """The asker checks the answer with the reference and the contact they gave; nothing else is shown."""
    e = session.scalar(select(Enquiry).where(Enquiry.reference == (reference or "").strip().upper()))
    if e is None or e.contact.lower() != (contact or "").strip().lower():
        raise QolError("no enquiry matches those details")
    return {"reference": e.reference, "status": e.status, "answer": e.answer}


def _desk(who: Principal) -> None:
    if not who.has_role("clerk", "principal", "vice_principal", "admin", "super_admin"):
        raise eng.NotAllowed("not allowed")


def listing(session: Session, who: Principal, status_: str = "new") -> list[dict]:
    _desk(who)
    q = select(Enquiry).order_by(Enquiry.id).limit(200)
    if status_ != "all":
        q = q.where(Enquiry.status == status_)
    return [{"id": e.id, "reference": e.reference, "name": e.name, "contact": e.contact, "topic": e.topic, "message": e.message, "status": e.status, "answer": e.answer} for e in session.scalars(q)]


def answer(session: Session, who: Principal, eid: int, text: str) -> dict:
    _desk(who)
    e = session.get(Enquiry, eid)
    if e is None:
        raise QolError("not found")
    text = (text or "").strip()
    if len(text) < 3:
        raise QolError("write an answer")
    e.status, e.answer, e.answered_by_staff_id = "answered", text[:1000], who.id
    audit.record(session, actor_kind="staff", actor_key=who.key, action="enquiry.answered", object_type="enquiry", object_id=e.reference, detail={})
    return {"reference": e.reference, "status": e.status}
