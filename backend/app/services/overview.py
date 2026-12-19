# ruff: noqa: E501
"""The Principal's overview: what is waiting across the whole college, in one list, each item linking
to the place where it is handled. Counts only; no student's name or detail appears here."""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import requests as eng
from app.models import (
    Applicant,
    Incident,
    MaintenanceTask,
    Project,
    Publication,
    ServiceRequest,
    StockItem,
)
from app.models import Request as WfRequest
from app.sections import SECTIONS
from app.security.principal import Principal

OPEN = ("submitted", "in_progress", "needs_info")


def _n(session: Session, stmt) -> int:
    return session.scalar(stmt) or 0


def snapshot(session: Session, who: Principal) -> dict:
    if who.kind != "staff" or not who.has_role("principal", "vice_principal", "admin", "super_admin"):
        raise eng.NotAllowed("not allowed")
    cards = []
    per = dict(session.execute(select(ServiceRequest.section, func.count()).where(ServiceRequest.status.in_(OPEN)).group_by(ServiceRequest.section)).all())
    for key, n in sorted(per.items(), key=lambda kv: -kv[1]):
        if key in SECTIONS:
            cards.append({"key": f"requests:{key}", "label": f"{SECTIONS[key]['name']}: open requests", "count": n, "to": f"/section/{key}"})
    extra = [
        ("signing", "Certificates waiting for signature", _n(session, select(func.count()).select_from(WfRequest).where(WfRequest.kind == "certificate", WfRequest.status == "awaiting_signature")), "/staff/signing"),
        ("incidents", "Open security incidents", _n(session, select(func.count()).select_from(Incident).where(Incident.status == "open")), "/staff/incidents"),
        ("incidents_high", "High-severity incidents still open", _n(session, select(func.count()).select_from(Incident).where(Incident.status == "open", Incident.severity == "high")), "/staff/incidents"),
        ("admissions", "Applications not yet checked", _n(session, select(func.count()).select_from(Applicant).where(Applicant.status == "applied")), "/staff/admissions"),
        ("upkeep", "Upkeep jobs overdue", _n(session, select(func.count()).select_from(MaintenanceTask).where(MaintenanceTask.active, MaintenanceTask.next_due < date.today())), "/staff/upkeep"),
        ("stock", "Stock items at or below reorder level", _n(session, select(func.count()).select_from(StockItem).where(StockItem.quantity <= StockItem.reorder_level)), "/staff/stores"),
        ("publications", "Publications waiting to be verified", _n(session, select(func.count()).select_from(Publication).where(Publication.status == "submitted")), "/staff/research"),
        ("projects", "Project proposals waiting for a guide", _n(session, select(func.count()).select_from(Project).where(Project.status == "proposed")), "/staff/projects"),
    ]
    cards += [{"key": k, "label": label, "count": n, "to": to} for k, label, n, to in extra if n]
    return {"cards": cards, "all_clear": not cards}
