# ruff: noqa: E501
"""The service desk: requests a student makes to a section, and the section's work on them.

Every kind of request is a small form from `app.sections.CATALOG`. If it carries a fee, the request
waits for payment at Accounts and goes to the section's queue when paid.
"""

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import sections as sec
from app.engine import audit
from app.engine import requests as eng
from app.models import Scholarship, SectionCharge, ServiceRequest, Staff, Student
from app.notify import service as notify
from app.notify.service import channels_for as _channels_for
from app.security.principal import Principal
from app.services import charges

ACTIONS = {"start": "in_progress", "ask_info": "needs_info", "complete": "completed", "reject": "rejected"}
OPEN = ("awaiting_payment", "submitted", "in_progress", "needs_info")


class DeskError(eng.EngineError):
    pass


def _channels(student: Student) -> tuple[str, ...]:
    return _channels_for(student)


def _clean(field: dict, raw) -> str | None:
    val = "" if raw is None else str(raw).strip()
    if not val:
        if field["required"]:
            raise DeskError(f"{field['label']}: this is needed")
        return None
    if len(val) > 1000:
        raise DeskError(f"{field['label']}: too long")
    t = field["type"]
    if t == "number":
        try:
            n = int(val)
        except ValueError:
            raise DeskError(f"{field['label']}: enter a whole number") from None
        if n < 0:
            raise DeskError(f"{field['label']}: cannot be negative")
        return str(n)
    if t == "date":
        try:
            date.fromisoformat(val)
        except ValueError:
            raise DeskError(f"{field['label']}: enter a date") from None
    if t == "choice" and val not in field["options"]:
        raise DeskError(f"{field['label']}: choose one of the options")
    return val


def _dict(session: Session, r: ServiceRequest, *, staff_view: bool = False) -> dict:
    cat = sec.CATALOG.get(r.type, {})
    ch = session.get(SectionCharge, r.charge_id) if r.charge_id else None
    out = {
        "id": r.id, "reference": r.reference, "section": r.section, "type": r.type,
        "label": cat.get("label", r.type), "status": r.status, "note": r.note,
        "answers": [
            {"label": f["label"], "value": r.answers.get(f["name"])}
            for f in cat.get("fields", []) if r.answers.get(f["name"]) is not None
        ],
        "history": r.history, "created_at": r.created_at.isoformat() if r.created_at else None,
        "charge": {"id": ch.id, "amount": ch.amount, "status": ch.status} if ch else None,
    }  # fmt: skip
    if staff_view:
        if r.student_id:
            s = session.get(Student, r.student_id)
            out.update({"registration_no": s.registration_no, "student": s.full_name})
        else:
            m = session.get(Staff, r.staff_id)
            out.update({"registration_no": m.staff_code, "student": m.full_name, "from_staff": True})
    return out


def _event(r: ServiceRequest, who: str, event: str, note: str | None = None) -> None:
    r.history = [*(r.history or []), {"at": datetime.now(UTC).isoformat(), "by": who, "event": event, "note": note}]


def submit_staff(session: Session, who: Principal, type_key: str, answers: dict) -> dict:
    """A staff member asks a section for something (leave, a requisition, a repair, access)."""
    cat = sec.CATALOG.get(type_key)
    if cat is None or cat.get("for", "student") == "student":
        raise DeskError("no such request type")
    if who.kind != "staff":
        raise DeskError("staff only")
    clean = _answers(cat, answers)
    if type_key == "staff_leave":
        from app.services import hr  # noqa: PLC0415

        hr.validate_leave(session, who.id, clean)
    if type_key != "staff_leave" and session.scalar(
        select(func.count()).select_from(ServiceRequest).where(
            ServiceRequest.staff_id == who.id, ServiceRequest.type == type_key,
            ServiceRequest.status.in_(OPEN),
        )
    ):
        raise DeskError("you already have this request open; wait for the section or cancel it")
    r = ServiceRequest(
        reference="tmp-" + uuid.uuid4().hex[:12], staff_id=who.id, section=cat["section"],
        type=type_key, answers=clean, status="submitted", history=[],
    )  # fmt: skip
    session.add(r)
    session.flush()
    r.reference = f"SRV-{datetime.now(UTC).year}-{r.id:06d}"
    _event(r, who.key, "submitted")
    audit.record(
        session, actor_kind="staff", actor_key=who.key, action="service.submitted",
        object_type="service_request", object_id=r.reference, detail={"type": type_key, "section": r.section},
    )  # fmt: skip
    return _dict(session, r)


def _answers(cat: dict, answers: dict) -> dict:
    clean: dict = {}
    for f in cat["fields"]:
        v = _clean(f, answers.get(f["name"]))
        if v is not None:
            clean[f["name"]] = v
    return clean


GRACE_MAX = 5


EXTEND_MAX = 30


def _due_for(session: Session, student: Student, head: str):
    from app.models import FeeHead, StudentDue  # noqa: PLC0415

    rows = session.execute(select(StudentDue, FeeHead).join(FeeHead, FeeHead.id == StudentDue.fee_head_id).where(StudentDue.student_id == student.id, StudentDue.amount_paid < StudentDue.amount_due).order_by(StudentDue.due_date))
    return next(((d, h) for d, h in rows if h.name.strip().lower() == head.strip().lower()), None)


def _validate_student(session: Session, student: Student, type_key: str, clean: dict) -> None:
    if type_key == "fee_extension":
        days = int(clean["days"])
        if not 1 <= days <= EXTEND_MAX:
            raise DeskError(f"you can ask for 1 to {EXTEND_MAX} more days")
        found = _due_for(session, student, clean["head"])
        if found is None:
            raise DeskError("you have no unpaid due with that name")
        d, h = found
        clean["head"] = h.name
        again = session.scalar(select(func.count()).select_from(ServiceRequest).where(ServiceRequest.student_id == student.id, ServiceRequest.type == "fee_extension", ServiceRequest.status == "completed", ServiceRequest.answers["head"].astext == h.name, ServiceRequest.answers["year"].astext == d.academic_year))
        if again:
            raise DeskError("this due has already been extended once")
        clean["year"] = d.academic_year
        return
    if type_key != "grace_marks":
        return
    from app.services import exam_backs as eb  # noqa: PLC0415

    short = int(clean["marks_short"])
    if not 1 <= short <= GRACE_MAX:
        raise DeskError(f"grace marks are considered only when you are 1 to {GRACE_MAX} marks short")
    code = clean["code"].strip().upper()
    subs = eb.result_subjects(session, student)
    if code not in subs:
        raise DeskError("that subject is not in your results")
    clean["code"] = code


def submit(session: Session, student: Student, type_key: str, answers: dict) -> dict:
    cat = sec.CATALOG.get(type_key)
    if cat is None or cat.get("for", "student") == "staff":
        raise DeskError("no such request type")
    clean = _answers(cat, answers)
    _validate_student(session, student, type_key, clean)
    open_same = session.scalar(
        select(func.count()).select_from(ServiceRequest).where(
            ServiceRequest.student_id == student.id, ServiceRequest.type == type_key,
            ServiceRequest.status.in_(OPEN),
        )
    )
    if open_same:
        raise DeskError("you already have this request open; wait for the section or cancel it")
    r = ServiceRequest(
        reference="tmp-" + uuid.uuid4().hex[:12], student_id=student.id, section=cat["section"],
        type=type_key, answers=clean, status="submitted", history=[],
    )  # fmt: skip
    session.add(r)
    session.flush()
    r.reference = f"SRV-{datetime.now(UTC).year}-{r.id:06d}"
    _event(r, student.registration_no, "submitted")
    fee = charges.rate(session, cat["fee"], student) if cat["fee"] else 0
    if fee > 0:
        ch = charges.create(
            session, student, section=cat["section"], kind="service", description=cat["label"],
            lines=[{"label": cat["label"], "amount": fee}], return_path=f"/section/{cat['section']}",
            source_type="service_request", source_id=r.id,
        )  # fmt: skip
        r.charge_id, r.status = ch.id, "awaiting_payment"
    if type_key == "scholarship_apply":
        today = datetime.now(UTC).date()
        year = f"{today.year}-{str(today.year + 1)[2:]}" if today.month >= 6 else f"{today.year - 1}-{str(today.year)[2:]}"
        session.add(
            Scholarship(
                student_id=student.id, scheme=clean.get("scheme", "Scholarship")[:120],
                academic_year=year, status="applied",
                history=[{"at": datetime.now(UTC).isoformat(), "status": "applied", "note": f"Applied through the Admin Office ({r.reference})"}],
            )
        )
    session.flush()
    audit.record(
        session, actor_kind="student", actor_key=student.registration_no, action="service.submitted",
        object_type="service_request", object_id=r.reference, detail={"type": type_key, "section": r.section},
    )  # fmt: skip
    return _dict(session, r)


@charges.on_paid("service")
def _service_paid(session: Session, c: SectionCharge) -> None:
    r = session.get(ServiceRequest, c.source_id)
    if r is not None and r.status == "awaiting_payment":
        r.status = "submitted"
        _event(r, "accounts", "paid", f"Receipt for Rs {c.amount}")


@charges.on_paid("service:reversed")
def _service_reversed(session: Session, c: SectionCharge) -> None:
    r = session.get(ServiceRequest, c.source_id)
    if r is not None and r.status == "submitted":
        r.status = "awaiting_payment"


def mine_staff(session: Session, who: Principal, section: str | None = None) -> list[dict]:
    stmt = select(ServiceRequest).where(ServiceRequest.staff_id == who.id)
    if section:
        stmt = stmt.where(ServiceRequest.section == section)
    return [_dict(session, r) for r in session.scalars(stmt.order_by(ServiceRequest.id.desc()).limit(100))]


def mine(session: Session, student: Student, section: str | None = None) -> list[dict]:
    stmt = select(ServiceRequest).where(ServiceRequest.student_id == student.id)
    if section:
        stmt = stmt.where(ServiceRequest.section == section)
    return [_dict(session, r) for r in session.scalars(stmt.order_by(ServiceRequest.id.desc()).limit(100))]


def _own(session: Session, student, req_id: int) -> ServiceRequest:
    """`student` may be a Student or a staff Principal: whoever made the request."""
    r = session.get(ServiceRequest, req_id)
    mine_ = (
        r is not None
        and (
            (isinstance(student, Principal) and student.kind == "staff" and r.staff_id == student.id)
            or (isinstance(student, Student) and r.student_id == student.id)
        )
    )
    if not mine_:
        raise DeskError("not found")
    return r


def cancel(session: Session, student: Student, req_id: int) -> dict:
    r = _own(session, student, req_id)
    if r.status not in ("awaiting_payment", "submitted", "needs_info"):
        raise DeskError("this request is already being worked on")
    if r.charge_id:
        ch = session.get(SectionCharge, r.charge_id)
        if ch.status == "paid":
            raise DeskError("this request is paid; ask the section")
        charges.cancel(session, ch)
    r.status, r.closed_at = "cancelled", datetime.now(UTC)
    _event(r, getattr(student, "registration_no", None) or student.key, "cancelled")
    return _dict(session, r)


def reply(session: Session, student: Student, req_id: int, text: str) -> dict:
    r = _own(session, student, req_id)
    if r.status != "needs_info":
        raise DeskError("the section is not waiting for anything from you")
    text = (text or "").strip()
    if not text:
        raise DeskError("write your reply")
    r.status = "submitted"
    _event(r, getattr(student, "registration_no", None) or student.key, "replied", text[:400])
    return _dict(session, r)


# ---------------------------------------------------------------- the section's side


def _check(who: Principal, section: str) -> None:
    if section not in sec.SECTIONS or not sec.works_in(who, section):
        raise eng.NotAllowed("not allowed")


def queue(session: Session, who: Principal, section: str, status: str = "open") -> list[dict]:
    _check(who, section)
    stmt = select(ServiceRequest).where(ServiceRequest.section == section)
    if status == "open":
        stmt = stmt.where(ServiceRequest.status.in_(("submitted", "in_progress", "needs_info")))
    elif status != "all":
        stmt = stmt.where(ServiceRequest.status == status)
    return [_dict(session, r, staff_view=True) for r in session.scalars(stmt.order_by(ServiceRequest.id).limit(300))]


def counts(session: Session, who: Principal) -> dict[str, int]:
    """Open requests per section the person works in (for the badges on the section tiles)."""
    out = {}
    for key in sec.SECTIONS:
        if sec.works_in(who, key):
            out[key] = session.scalar(
                select(func.count()).select_from(ServiceRequest).where(
                    ServiceRequest.section == key,
                    ServiceRequest.status.in_(("submitted", "in_progress", "needs_info")),
                )
            ) or 0
    return out


def _apply_extension(session: Session, r: ServiceRequest, note: str | None) -> str:
    """Approving moves the due date on; the student sees the new date in the message."""
    from datetime import timedelta  # noqa: PLC0415

    student = session.get(Student, r.student_id)
    found = _due_for(session, student, r.answers.get("head", ""))
    if found is None:
        return (note or "").strip() or "Nothing left to extend; the due is already paid."
    d, _ = found
    d.due_date = max(d.due_date, date.today()) + timedelta(days=min(int(r.answers.get("days", 0)), EXTEND_MAX))
    return f"{(note or '').strip()} New due date: {d.due_date:%d %b %Y}.".strip()[:400]


def _grace_awarded(note: str | None) -> int:
    """The exam cell starts the note with the marks awarded (1 to 5): "3 marks, moderation rule"."""
    import re  # noqa: PLC0415

    m = re.match(r"\s*(\d+)", note or "")
    if not m or not 1 <= int(m.group(1)) <= GRACE_MAX:
        raise DeskError(f"start the note with the number of marks awarded (1 to {GRACE_MAX})")
    return int(m.group(1))


def _apply_grace(session: Session, r: ServiceRequest, awarded: int, note: str) -> str:
    """Enough grace clears the subject from the student's backlogs; too little leaves it and says so."""
    from app.models import BacklogSubject  # noqa: PLC0415
    from app.services import exam_backs as eb  # noqa: PLC0415

    student = session.get(Student, r.student_id)
    short = int(r.answers.get("marks_short", 0))
    eb.sync_backlogs(session, student)
    row = session.scalar(select(BacklogSubject).where(BacklogSubject.student_id == student.id, BacklogSubject.subject_code == r.answers.get("code")))
    if row is not None and row.status == "pending" and awarded >= short:
        row.status, row.cleared_on, row.source = "cleared", date.today(), "grace"
        eb.sync_backlogs(session, student)
        return f"{note} Subject cleared from your backlogs."[:400]
    if awarded < short:
        return f"{note} Still {short - awarded} short, so the subject stays a backlog."[:400]
    return note


def act(session: Session, who: Principal, req_id: int, action: str, note: str | None = None) -> dict:
    r = session.get(ServiceRequest, req_id)
    if r is None:
        raise DeskError("not found")
    _check(who, r.section)
    if r.staff_id == who.id:
        raise eng.NotAllowed("you cannot decide your own request")
    new = ACTIONS.get(action)
    if new is None:
        raise DeskError("unknown action")
    note = (note or "").strip()[:400] or None
    if action in ("ask_info", "reject") and not note:
        raise DeskError("say what you need from the student" if action == "ask_info" else "say why it is declined")
    if r.status in ("awaiting_payment", "completed", "rejected", "cancelled"):
        raise DeskError(f"this request is {r.status.replace('_', ' ')}")
    if r.type == "fee_extension" and action == "complete":
        note = _apply_extension(session, r, note)
    awarded = _grace_awarded(note) if r.type == "grace_marks" and action == "complete" else None
    r.status, r.note, r.handled_by_staff_id = new, note, who.id
    if awarded is not None:
        note = _apply_grace(session, r, awarded, note)
        r.note = note
    if new in ("completed", "rejected"):
        r.closed_at = datetime.now(UTC)
    _event(r, who.key, action, note)
    audit.record(
        session, actor_kind=who.kind, actor_key=who.key, action=f"service.{action}",
        object_type="service_request", object_id=r.reference, detail={"section": r.section},
    )  # fmt: skip
    label = sec.CATALOG.get(r.type, {}).get("label", r.type)
    if r.student_id:
        s = session.get(Student, r.student_id)
        who_to, chans = ("student", s.id), _channels(s)
    else:
        who_to, chans = ("staff", r.staff_id), ("in_app",)
    notify.enqueue(
        session, who_to, "section.update",
        {"what": label, "status": new.replace("_", " "), "note": note or ""},
        channels=chans, dedupe=f"service:{r.id}:{new}:{len(r.history)}",
    )  # fmt: skip
    return _dict(session, r, staff_view=True)


def reapply(session: Session, who, req_id: int) -> dict:
    """Start a fresh request from a declined or cancelled one, with the same answers."""
    old = _own(session, who, req_id)
    if old.status not in ("rejected", "cancelled"):
        raise DeskError("only a declined or cancelled request can be sent again")
    if isinstance(who, Principal):
        return submit_staff(session, who, old.type, dict(old.answers))
    return submit(session, who, old.type, dict(old.answers))


def act_many(session: Session, who: Principal, section: str, ids: list[int], action: str, note: str | None) -> dict:
    """The same decision for several requests at once; each one is checked on its own."""
    _check(who, section)
    if not ids or len(ids) > 50:
        raise DeskError("choose between 1 and 50 requests")
    done, failed = [], []
    for rid in dict.fromkeys(ids):
        r = session.get(ServiceRequest, rid)
        if r is None or r.section != section:
            failed.append({"id": rid, "why": "not found"})
            continue
        try:
            with session.begin_nested():
                act(session, who, rid, action, note)
            done.append(rid)
        except eng.EngineError as exc:
            failed.append({"id": rid, "why": str(exc)})
    return {"done": done, "failed": failed}


def queue_csv(session: Session, who: Principal, section: str, status: str = "all") -> str:
    import csv  # noqa: PLC0415
    import io  # noqa: PLC0415

    rows = queue(session, who, section, status)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["reference", "type", "from", "name", "status", "note", "answers", "submitted"])
    for r in rows:
        w.writerow([
            r["reference"], r["label"], r.get("registration_no"), r.get("student"), r["status"], r["note"] or "",
            "; ".join(f"{a['label']}: {a['value']}" for a in r["answers"]), r["created_at"],
        ])
    return out.getvalue()
