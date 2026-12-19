"""Text-message commands for students on a feature phone, or with no data left.

    HELP                       list the commands
    STATUS                     the latest three requests
    STATUS 1234                one request, by the number at the end of its reference
    PASS 2                     a day-out pass starting now, for 2 hours
    COMPLAIN electrical text   report a problem in your own room
    CANCEL 1234                withdraw a request

The sender is recognised by the mobile number on record. A number shared by several students
is refused, because an SMS carries no password and a guess would act for the wrong person.
Replies are kept short enough for one or two messages.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import requests as eng
from app.models import Request, SmsMessage, Student
from app.security.principal import Principal
from app.services import complaints, gatepass
from app.workflows import complaint as complaint_wf

HELP = (
    "KAMPUS. STATUS | STATUS 1234 | PASS 2 (hours) | "
    "COMPLAIN electrical <what is wrong> | CANCEL 1234"
)
MAX_REPLY = 300


def _human(status: str) -> str:
    return status.replace("_", " ")


def _mine(session: Session, student_id: int, number: str | None = None) -> list[Request]:
    stmt = (
        select(Request)
        .where(Request.requester_student_id == student_id)
        .order_by(Request.id.desc())
    )
    rows = list(session.scalars(stmt.limit(200)))
    if number:
        digits = number.lstrip("0") or "0"
        rows = [r for r in rows if r.reference.rsplit("-", 1)[-1].lstrip("0") == digits]
    return rows


def _sender(session: Session, mobile: str) -> Student | None:
    found = session.scalars(select(Student).where(Student.mobile == mobile).limit(2)).all()
    return found[0] if len(found) == 1 else None


def handle(session: Session, mobile: str, text: str, *, now: datetime | None = None) -> str:
    """Run one command and return the reply text. Never raises for bad input."""
    now = now or datetime.now(UTC)
    mobile = "".join(ch for ch in (mobile or "") if ch.isdigit())[-10:]
    student = _sender(session, mobile) if mobile else None
    if student is None:
        return (
            "This number is not registered for KAMPUS. Please use the app or ask the office."
        )
    who = Principal("student", student.id, student.registration_no)

    words = (text or "").strip().split()
    cmd = words[0].upper() if words else ""
    args = words[1:]
    try:
        reply = _run(session, who, student, cmd, args, now)
    except eng.EngineError as exc:
        reply = f"Sorry: {exc}"
    return reply[:MAX_REPLY]


def _run(
    session: Session, who: Principal, student: Student, cmd: str, args: list[str], now: datetime
) -> str:
    if cmd in ("", "HELP", "?"):
        return HELP

    if cmd == "STATUS":
        rows = _mine(session, student.id, args[0] if args else None)
        if not rows:
            return "No request found."
        return " | ".join(f"{r.reference}: {_human(r.status)}" for r in rows[: 1 if args else 3])

    if cmd == "PASS":
        if not args or not args[0].isdigit() or not 1 <= int(args[0]) <= 12:
            return "Send PASS and the hours you will be out, for example PASS 2."
        start = now + timedelta(minutes=1)
        req = gatepass.request_pass(
            session, who, ptype="day_out", from_at=start,
            to_at=start + timedelta(hours=int(args[0])),
            destination="Not given (SMS request)", reason="Requested by SMS", now=now,
        )  # fmt: skip
        return f"Pass {req.reference} asked for {args[0]} hours. Status: {_human(req.status)}."

    if cmd == "COMPLAIN":
        category = args[0].lower() if args else ""
        if category not in complaint_wf.CATEGORIES or len(args) < 2:
            return "Send COMPLAIN <type> <what is wrong>. Types: " + ", ".join(
                sorted(complaint_wf.CATEGORIES)
            )
        req, duplicate = complaints.file_complaint(
            session, who, category=category, description=" ".join(args[1:]), now=now
        )
        extra = " Already reported in your room; you are added." if duplicate else ""
        return f"Complaint {req.reference} received.{extra}"

    if cmd == "CANCEL":
        rows = _mine(session, student.id, args[0] if args else None) if args else []
        if not rows:
            return "Send CANCEL and the request number, for example CANCEL 1234."
        req = rows[0]
        eng.transition(session, req.id, "withdraw", who)
        return f"{req.reference} withdrawn."

    return "Command not understood. " + HELP


def record_reply(session: Session, mobile: str, body: str, *, now: datetime | None = None) -> None:
    """Keep the reply where the phone simulator can show it."""
    session.add(SmsMessage(to_mobile=mobile, body=body, at=now or datetime.now(UTC)))
