# ruff: noqa: E501
"""When a staff member leaves: sign them out everywhere, end the roles they lent or were lent, and hand
their open work to a named colleague. Teaching, projects and lab slots need a human decision, so they
are listed in the report instead of being moved silently. HR, principals and admins only; never one's own."""

from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import (
    AuthSession,
    Credential,
    Delegation,
    LabSlot,
    Project,
    Request,
    ServiceRequest,
    Staff,
    Teaching,
)
from app.notify import service as notify
from app.security.principal import Principal
from app.services.qol import QolError

ALLOWED = ("hr_officer", "principal", "vice_principal", "admin", "super_admin")
DONE_REQ = ("closed", "completed", "rejected", "cancelled", "withdrawn", "resolved", "declined", "issued", "approved", "returned")
DONE_SERVICE = ("completed", "rejected", "cancelled", "withdrawn")


def _find(session: Session, code: str) -> Staff:
    s = session.scalar(select(Staff).where(Staff.staff_code == (code or "").strip()))
    if s is None:
        raise QolError("not found")
    return s


def preview(session: Session, who: Principal, code: str) -> dict:
    """What would need handing over, without changing anything."""
    if who.kind != "staff" or not who.has_role(*ALLOWED):
        raise eng.NotAllowed("not allowed")
    s = _find(session, code)
    return _report(session, s)


def _report(session: Session, s: Staff) -> dict:
    today = datetime.now(UTC)
    return {
        "staff": s.full_name, "code": s.staff_code, "status": s.status,
        "open_requests": len(list(session.scalars(select(Request.id).where(Request.assignee_staff_id == s.id, Request.status.notin_(DONE_REQ))))),
        "open_service_requests": len(list(session.scalars(select(ServiceRequest.id).where(ServiceRequest.handled_by_staff_id == s.id, ServiceRequest.status.notin_(DONE_SERVICE))))),
        "classes_taught": len(list(session.scalars(select(Teaching.id).where(Teaching.faculty_staff_id == s.id)))),
        "projects_guided": len(list(session.scalars(select(Project.id).where(Project.guide_staff_id == s.id, Project.status.in_(("proposed", "approved", "submitted")))))),
        "future_lab_slots": len(list(session.scalars(select(LabSlot.id).where(LabSlot.teacher_id == s.id, LabSlot.status == "open", LabSlot.starts_at >= today)))),
        "roles": sorted({r.role for r in s.roles}),
    }  # fmt: skip


def offboard(session: Session, who: Principal, code: str, handover_to: str, last_day: date | None = None) -> dict:
    if who.kind != "staff" or not who.has_role(*ALLOWED):
        raise eng.NotAllowed("not allowed")
    s = _find(session, code)
    if s.id == who.id:
        raise eng.NotAllowed("ask someone else to offboard you")
    if s.status == "resigned":
        raise QolError("this person has already left")
    heir = _find(session, handover_to)
    if heir.id == s.id or heir.status != "active":
        raise QolError("choose an active colleague to take over")
    before = _report(session, s)
    # open work moves to the colleague
    for r in session.scalars(select(Request).where(Request.assignee_staff_id == s.id, Request.status.notin_(DONE_REQ))):
        r.assignee_staff_id = heir.id
    for r in session.scalars(select(ServiceRequest).where(ServiceRequest.handled_by_staff_id == s.id, ServiceRequest.status.notin_(DONE_SERVICE))):
        r.handled_by_staff_id = heir.id
    # sign out everywhere and stop the account
    cred = session.scalar(select(Credential).where(Credential.staff_id == s.id))
    now = datetime.now(UTC)
    if cred is not None:
        for a in session.scalars(select(AuthSession).where(AuthSession.credential_id == cred.id, AuthSession.revoked_at.is_(None))):
            a.revoked_at = now
    # role loans in either direction end
    for d in session.scalars(select(Delegation).where(Delegation.revoked.is_(False), (Delegation.from_staff_id == s.id) | (Delegation.to_staff_id == s.id))):
        d.revoked = True
    s.status = "resigned"
    notify.enqueue(session, ("staff", heir.id), "section.update", {"what": f"Work handed over from {s.full_name}", "status": "handover", "note": f"{before['open_requests'] + before['open_service_requests']} open items are now yours"}, dedupe=f"offboard:{s.id}")
    audit.record(session, actor_kind="staff", actor_key=who.key, action="staff.offboarded", object_type="staff", object_id=s.staff_code, detail={"handover_to": heir.staff_code, "last_day": (last_day or date.today()).isoformat()})
    after = _report(session, s)
    return {"left": s.staff_code, "handed_to": heir.staff_code, "moved": {"requests": before["open_requests"], "service_requests": before["open_service_requests"]}, "needs_a_person": {"classes_taught": after["classes_taught"], "projects_guided": after["projects_guided"], "future_lab_slots": after["future_lab_slots"]}}
