# ruff: noqa: E501
"""One screen for today: what is on, what is due, what needs attention."""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import requests as eng
from app.models import (
    BackRegistration,
    HealthSlot,
    ServiceRequest,
    Student,
    StudentDue,
    VenueBooking,
)
from app.security.principal import Principal
from app.services import academics as ac
from app.services import assignments as asg
from app.services import charges, exams
from app.services import timetable as tt


def my_day(session: Session, who: Principal) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    today = date.today()
    now = datetime.now(UTC)
    s = session.get(Student, who.id)
    week = tt.week(session, who, today)
    classes = next((d["classes"] for d in week["days"] if d["date"] == today.isoformat()), [])
    att = ac.my_attendance(session, who)
    due = []
    for a in asg.my_assignments(session, who):
        if "mine" in a or a["overdue"]:
            continue
        when = datetime.fromisoformat(a["due_at"])
        if when - now <= timedelta(days=3):
            due.append({"title": a["title"], "subject": a["subject"], "due_at": a["due_at"]})
    exam_items = [{"name": e["name"], "status": e["status"], "reg_closes": e["reg_closes"]} for e in exams.my_exams(session, who) if e["can_register"]]
    owing = session.scalars(select(StudentDue).where(StudentDue.student_id == who.id)).all()
    unpaid = charges.mine(session, who.id, only_open=True)
    attention = []
    for x in att["subjects"]:
        if x["short"]:
            attention.append({"kind": "attendance", "text": f"{x['subject']}: attendance {x['percent']}% (minimum {att['minimum']}%). Attend {x['classes_to_recover']} classes in a row to recover.", "to": "/attendance"})
    bal = sum(max(d.amount_due - d.amount_paid, 0) for d in owing)
    if bal:
        attention.append({"kind": "fees", "text": f"Fees outstanding: Rs {bal}", "to": "/fees"})
    for c in unpaid:
        attention.append({"kind": "charge", "text": f"{c['description']}: Rs {c['amount']} to pay at Accounts", "to": "/accounts/charges"})
    for e in exam_items:
        attention.append({"kind": "exam", "text": f"Register for {e['name']}" + (f" before {e['reg_closes']}" if e["reg_closes"] else ""), "to": "/exams"})
    waiting = session.scalar(select(func.count()).select_from(ServiceRequest).where(ServiceRequest.student_id == who.id, ServiceRequest.status == "needs_info")) or 0
    if waiting:
        attention.append({"kind": "request", "text": f"{waiting} request(s) need an answer from you", "to": "/sections"})
    pending_back = session.scalar(select(func.count()).select_from(BackRegistration).where(BackRegistration.student_id == who.id, BackRegistration.status == "awaiting_payment")) or 0
    if pending_back:
        attention.append({"kind": "back", "text": "Back-paper registration is waiting for payment", "to": "/exams/backs"})
    appt = session.scalars(select(HealthSlot).where(HealthSlot.student_id == who.id, HealthSlot.status == "booked", HealthSlot.starts_at > now).order_by(HealthSlot.starts_at).limit(1)).first()
    books = session.scalars(select(VenueBooking).where(VenueBooking.student_id == who.id, VenueBooking.status == "approved", VenueBooking.starts_at > now).order_by(VenueBooking.starts_at).limit(2)).all()
    upcoming = []
    if appt:
        upcoming.append({"title": "Health centre" if appt.kind == "health" else "Counselling", "when": appt.starts_at.isoformat()})
    for b in books:
        upcoming.append({"title": f"Venue booking: {b.purpose}", "when": b.starts_at.isoformat()})
    return {"date": today.isoformat(), "name": s.full_name, "classes": classes, "due_soon": due, "attention": attention, "upcoming": upcoming, "attendance_overall": att["overall"]}


def set_reminders(session: Session, who: Principal, sms_also: bool) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    s = session.get(Student, who.id)
    s.sms_also = bool(sms_also)
    return {"sms_also": s.sms_also, "device_type": s.device_type}


def reminders(session: Session, who: Principal) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    s = session.get(Student, who.id)
    return {"sms_also": s.sms_also, "device_type": s.device_type, "sms_forced": s.device_type != "smartphone"}
