# ruff: noqa: E501
"""Security incident register. Guards, wardens and the administration log what happened (theft, a fight,
a fire, a vehicle problem...), a supervisor closes it with a note. High-severity incidents tell the
Principal straight away. Students never see this register; a named student is visible to staff only."""

import csv
import io
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Incident, Staff, StaffRole, Student
from app.notify import service as notify
from app.security.principal import Principal
from app.services.qol import QolError

KINDS = ("theft", "fight", "fire", "vehicle", "trespass", "medical", "damage", "other")
LOG = ("guard", "warden", "principal", "vice_principal", "admin", "super_admin")
CLOSE = ("warden", "principal", "vice_principal", "admin", "super_admin")


def _may(who: Principal, roles: tuple[str, ...]) -> None:
    if who.kind != "staff" or not who.has_role(*roles):
        raise eng.NotAllowed("not allowed")


def _d(session: Session, i: Incident) -> dict:
    s = session.get(Student, i.student_id) if i.student_id else None
    by = session.get(Staff, i.logged_by_staff_id)
    return {"id": i.id, "reference": i.reference, "kind": i.kind, "severity": i.severity, "place": i.place, "description": i.description, "occurred_at": i.occurred_at.isoformat(), "student": f"{s.full_name} ({s.registration_no})" if s else None, "status": i.status, "closing_note": i.closing_note, "logged_by": by.full_name}


def log(session: Session, who: Principal, kind: str, severity: str, place: str, description: str, occurred_at: datetime | None, registration_no: str | None) -> dict:
    _may(who, LOG)
    place, description = (place or "").strip(), (description or "").strip()
    if kind not in KINDS or severity not in ("low", "medium", "high"):
        raise QolError("choose the kind and the severity")
    if not place or len(description) < 10:
        raise QolError("say where it happened and describe it in a sentence or two")
    when = occurred_at or datetime.now(UTC)
    if when > datetime.now(UTC) + timedelta(minutes=5):
        raise QolError("an incident cannot be in the future")
    if when < datetime.now(UTC) - timedelta(days=7):
        raise QolError("log incidents within a week; for older ones write to the administration")
    sid = None
    if registration_no:
        st = session.scalar(select(Student).where(Student.registration_no == registration_no.strip()))
        if st is None:
            raise QolError("no student has that registration number")
        sid = st.id
    i = Incident(reference="INC-" + secrets.token_hex(3).upper(), kind=kind, severity=severity, place=place[:100], description=description[:800], occurred_at=when, student_id=sid, logged_by_staff_id=who.id)
    session.add(i)
    session.flush()
    if severity == "high":
        heads = session.scalars(select(StaffRole.staff_id).where(StaffRole.role.in_(("principal", "vice_principal"))).distinct())
        for h in heads:
            notify.enqueue(session, ("staff", h), "section.update", {"what": f"High-severity incident {i.reference}", "status": kind, "note": place}, dedupe=f"inc:{i.id}:{h}")
    audit.record(session, actor_kind="staff", actor_key=who.key, action="incident.logged", object_type="incident", object_id=i.reference, detail={"kind": kind, "severity": severity})
    return _d(session, i)


def listing(session: Session, who: Principal, status: str = "open") -> list[dict]:
    _may(who, LOG)
    q = select(Incident).order_by(Incident.occurred_at.desc()).limit(200)
    if status in ("open", "closed"):
        q = q.where(Incident.status == status)
    if not who.has_role("warden", "principal", "vice_principal", "admin", "super_admin"):
        q = q.where(Incident.logged_by_staff_id == who.id)  # a guard sees what they logged
    return [_d(session, i) for i in session.scalars(q)]


def close(session: Session, who: Principal, iid: int, note: str) -> dict:
    _may(who, CLOSE)
    i = session.get(Incident, iid)
    if i is None:
        raise QolError("not found")
    if i.status == "closed":
        raise QolError("already closed")
    note = (note or "").strip()
    if len(note) < 5:
        raise QolError("say what was done")
    i.status, i.closing_note, i.closed_by_staff_id = "closed", note[:400], who.id
    audit.record(session, actor_kind="staff", actor_key=who.key, action="incident.closed", object_type="incident", object_id=i.reference, detail={})
    return _d(session, i)


def report_csv(session: Session, who: Principal) -> str:
    _may(who, CLOSE)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["reference", "when", "kind", "severity", "place", "status", "description"])
    for i in session.scalars(select(Incident).order_by(Incident.occurred_at.desc()).limit(2000)):
        w.writerow([i.reference, i.occurred_at.isoformat(), i.kind, i.severity, i.place, i.status, i.description])
    return out.getvalue()
