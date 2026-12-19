# ruff: noqa: E501
"""A staff member's today: classes (with cover), invigilation, lab slots, loans of roles, leave."""

from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import requests as eng
from app.models import LabSlot, ServiceRequest
from app.security.principal import Principal
from app.services import delegation, seating
from app.services import timetable as tt


def today(session: Session, who: Principal) -> dict:
    if who.kind != "staff":
        raise eng.NotAllowed("staff only")
    d = date.today()
    week = tt.week(session, who, d)
    classes = next((x["classes"] for x in week["days"] if x["date"] == d.isoformat()), [])
    duties = [x for x in seating.my_duties(session, who) if x["day"] >= d.isoformat()][:5]
    labs = session.scalars(select(LabSlot).where(LabSlot.teacher_id == who.id, LabSlot.status == "open", LabSlot.starts_at >= datetime.now(UTC)).order_by(LabSlot.starts_at).limit(5)).all()
    loans = delegation.mine(session, who)
    away = session.scalar(select(func.count()).select_from(ServiceRequest).where(ServiceRequest.staff_id == who.id, ServiceRequest.type == "staff_leave", ServiceRequest.status == "approved"))
    return {
        "date": d.isoformat(), "roles": sorted(who.roles), "classes": classes, "duties": duties,
        "labs": [{"id": s.id, "lab": s.lab, "title": s.title, "starts_at": s.starts_at.isoformat()} for s in labs],
        "loans_received": [x for x in loans["received"] if not x["revoked"]], "approved_leaves": int(away or 0),
    }
