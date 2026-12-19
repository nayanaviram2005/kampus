"""Fee payments and receipts, online and at the counter, scholarships, and the counter queue.

Money is whole rupees. A receipt is never edited or deleted: a wrong one is reversed (by someone
other than the clerk who took it) and a new one is written. Every step goes into the audit chain.
"""

import hashlib
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import (
    FeeHead,
    Payment,
    PaymentIntent,
    QueueToken,
    Scholarship,
    Staff,
    Student,
    StudentDue,
)
from app.models.services import PAY_MODES, SCHOLARSHIP_STATES
from app.notify import service as notify
from app.notify.service import channels_for as _channels_for
from app.security import qr
from app.security.principal import Principal

INTENT_MINUTES = 30
STAFF_MODES = {"cash", "dd", "challan", "upi", "card"}
QUEUE_PURPOSES = {"fees": "fees", "scholarship": "scholarship", "certificates": "certificates",
                  "other": "other"}  # fmt: skip
QUEUE_CAPACITY = 300
AVG_MINUTES_DEFAULT = 5


class FeeError(eng.EngineError):
    pass


def _channels(student: Student) -> tuple[str, ...]:
    return _channels_for(student)


# ---------------------------------------------------------------- dues


def dues_view(session: Session, student_id: int) -> dict:
    rows = session.execute(
        select(StudentDue, FeeHead)
        .join(FeeHead, FeeHead.id == StudentDue.fee_head_id)
        .where(StudentDue.student_id == student_id)
        .order_by(StudentDue.due_date, StudentDue.id)
    ).all()
    today = datetime.now(UTC).date()
    items = [
        {
            "id": d.id, "head": h.name, "year": d.academic_year, "due": d.amount_due,
            "paid": d.amount_paid, "balance": max(0, d.amount_due - d.amount_paid),
            "due_date": d.due_date.isoformat(),
            "overdue": d.amount_paid < d.amount_due and d.due_date < today,
        }
        for d, h in rows
    ]  # fmt: skip
    return {"items": items, "outstanding": sum(i["balance"] for i in items)}


# ---------------------------------------------------------------- payments


def _payment_dict(session: Session, p: Payment) -> dict:
    due = session.get(StudentDue, p.due_id) if p.due_id else None
    head = session.get(FeeHead, due.fee_head_id).name if due else "Fee"
    if p.charge_id:
        from app.models import SectionCharge  # noqa: PLC0415

        ch = session.get(SectionCharge, p.charge_id)
        head = ch.description if ch else head
    return {
        "receipt_no": p.receipt_no, "amount": p.amount, "mode": p.mode, "head": head,
        "paid_at": p.paid_at.isoformat(), "status": p.status, "paid_by": p.paid_by,
        "txn_ref": p.txn_ref, "verify_code": p.verify_code,
    }  # fmt: skip


def record_payment(
    session: Session, staff: Principal | None, student: Student, *, due_id: int, amount: int,
    mode: str, txn_ref: str | None = None, paid_by: str | None = None,
    now: datetime | None = None,
) -> Payment:  # fmt: skip
    """Take money against one due. `staff` is None for a confirmed online payment."""
    now = now or datetime.now(UTC)
    if mode not in PAY_MODES:
        raise FeeError(f"payment mode must be one of {sorted(PAY_MODES)}")
    if staff is not None and mode not in STAFF_MODES:
        raise FeeError("online payments are made by the student, not entered by staff")
    if not isinstance(amount, int) or amount <= 0:
        raise FeeError("the amount must be a whole number of rupees above zero")
    txn_ref = (txn_ref or "").strip() or None
    if mode in ("dd", "challan", "upi", "card", "online") and txn_ref is None:
        raise FeeError("enter the transaction, DD or challan number")

    due = session.scalars(
        select(StudentDue).where(StudentDue.id == due_id).with_for_update()
    ).first()
    if due is None or due.student_id != student.id:
        raise FeeError("that fee is not due from this student")
    balance = due.amount_due - due.amount_paid
    if amount > balance:
        raise FeeError(f"only Rs {max(balance, 0)} is due on this fee")

    seq = session.scalar(text("SELECT nextval('receipt_seq')"))
    receipt_no = f"RCP-{now.year}-{seq:06d}"
    pay = Payment(
        receipt_no=receipt_no, student_id=student.id, due_id=due.id, amount=amount, mode=mode,
        txn_ref=txn_ref, paid_by=(paid_by or "").strip() or None,
        received_by_staff_id=staff.id if staff else None, paid_at=now,
        verify_code=qr.issue_receipt(receipt_no, now),
    )  # fmt: skip
    try:
        with session.begin_nested():
            session.add(pay)
            session.flush()
    except IntegrityError:
        raise FeeError("this transaction number has already been recorded") from None
    due.amount_paid += amount
    audit.record(
        session, actor_kind=staff.kind if staff else "system",
        actor_key=staff.key if staff else mode,
        action="payment.recorded", object_type="payment", object_id=receipt_no,
        detail={"student": student.registration_no, "amount": amount, "mode": mode,
                "due_id": due.id}, at=now,
    )  # fmt: skip
    head = session.get(FeeHead, due.fee_head_id).name
    notify.enqueue(
        session, ("student", student.id), "payment.received",
        {"amount": amount, "head": head, "receipt": receipt_no},
        channels=_channels(student), dedupe=f"{receipt_no}:received",
    )  # fmt: skip
    return pay


def reverse_payment(
    session: Session, who: Principal, receipt_no: str, note: str, now: datetime | None = None
) -> Payment:
    """Undo a receipt taken in error. Only admin-level staff, and never the person who took it."""
    now = now or datetime.now(UTC)
    if not who.has_role("admin", "super_admin", "principal"):
        raise eng.NotAllowed("only the administration may reverse a receipt")
    if not (note or "").strip():
        raise FeeError("say why the receipt is being reversed")
    pay = session.scalars(
        select(Payment).where(Payment.receipt_no == receipt_no).with_for_update()
    ).first()
    if pay is None:
        raise FeeError("no such receipt")
    if pay.status == "reversed":
        raise FeeError("this receipt is already reversed")
    if pay.received_by_staff_id == who.id:
        raise eng.NotAllowed("you took this payment, so someone else must reverse it")
    if pay.charge_id:
        from app.services import charges  # noqa: PLC0415

        charges.reverse(session, pay)
    else:
        due = session.get(StudentDue, pay.due_id)
        due.amount_paid = max(0, due.amount_paid - pay.amount)
    pay.status, pay.reversed_by_staff_id, pay.reversed_at = "reversed", who.id, now
    pay.reversal_note = note.strip()
    audit.record(
        session, actor_kind=who.kind, actor_key=who.key, action="payment.reversed",
        object_type="payment", object_id=receipt_no, detail={"note": note.strip()}, at=now,
    )  # fmt: skip
    student = session.get(Student, pay.student_id)
    notify.enqueue(
        session, ("student", student.id), "payment.reversed",
        {"amount": pay.amount, "receipt": receipt_no},
        channels=_channels(student), dedupe=f"{receipt_no}:reversed",
    )  # fmt: skip
    return pay


def receipts_for(session: Session, student_id: int, limit: int = 50) -> list[dict]:
    rows = session.scalars(
        select(Payment).where(Payment.student_id == student_id)
        .order_by(Payment.paid_at.desc(), Payment.id.desc()).limit(limit)
    )  # fmt: skip
    return [_payment_dict(session, p) for p in rows]


def receipt_for(
    session: Session, who: Principal, receipt_no: str
) -> tuple[Payment, Student] | None:
    pay = session.scalar(select(Payment).where(Payment.receipt_no == receipt_no.upper()))
    if pay is None:
        return None
    if who.kind == "student":
        if who.id != pay.student_id:
            return None
    elif not who.has_role("accounts", "admin", "super_admin", "principal"):
        return None
    return pay, session.get(Student, pay.student_id)


def verify_receipt(session: Session, token: str) -> dict:
    """Public check of a printed receipt. Says only what a verifier needs."""
    try:
        number, stamp = qr.verify_receipt(token)
    except qr.BadToken:
        return {"valid": False, "kind": "receipt", "reason": "This code is not genuine."}
    pay = session.scalar(select(Payment).where(Payment.receipt_no == number))
    if pay is None or abs((pay.paid_at - stamp).total_seconds()) > 1:
        return {"valid": False, "kind": "receipt", "reason": "No such receipt."}
    if pay.status == "reversed":
        return {"valid": False, "kind": "receipt", "reason": "This receipt was reversed.",
                "receipt_no": number}  # fmt: skip
    return {
        "valid": True, "kind": "receipt", "receipt_no": number, "amount": pay.amount,
        "paid_on": pay.paid_at.date().isoformat(),
    }  # fmt: skip


# ---------------------------------------------------------------- online payment


def start_intent(
    session: Session, student: Student, due_id: int, amount: int, now: datetime | None = None
) -> PaymentIntent:
    now = now or datetime.now(UTC)
    due = session.get(StudentDue, due_id)
    if due is None or due.student_id != student.id:
        raise FeeError("that fee is not due from you")
    balance = due.amount_due - due.amount_paid
    if not isinstance(amount, int) or not 0 < amount <= balance:
        raise FeeError(f"enter an amount between 1 and {max(balance, 0)}")
    intent = PaymentIntent(
        id=uuid.uuid4().hex, student_id=student.id, due_id=due.id, amount=amount,
        expires_at=now + timedelta(minutes=INTENT_MINUTES),
    )  # fmt: skip
    session.add(intent)
    session.flush()
    return intent


def confirm_intent(
    session: Session, intent_id: str, gateway_ref: str, now: datetime | None = None
) -> Payment:
    """The gateway says the money arrived. Safe to call twice: the second call returns the same
    receipt, so a repeated webhook never double-credits a student."""
    now = now or datetime.now(UTC)
    intent = session.scalars(
        select(PaymentIntent).where(PaymentIntent.id == intent_id).with_for_update()
    ).first()
    if intent is None:
        raise FeeError("unknown payment")
    if intent.status == "paid":
        return session.get(Payment, intent.payment_id)
    if intent.status != "pending":
        raise FeeError("this payment was not completed")
    gateway_ref = (gateway_ref or "").strip()
    if not gateway_ref:
        raise FeeError("the gateway reference is missing")
    student = session.get(Student, intent.student_id)
    if intent.charge_id:
        from app.services import charges  # noqa: PLC0415

        pay = charges.record_payment(
            session, None, student, intent.charge_id, mode="online", txn_ref=gateway_ref, now=now
        )
        intent.status, intent.gateway_ref, intent.payment_id = "paid", gateway_ref, pay.id
        return pay
    # Money that really arrived is credited even if the student was slow: expiry only stops
    # starting a payment late, it never throws away a confirmed one.
    pay = record_payment(
        session, None, student, due_id=intent.due_id, amount=intent.amount, mode="online",
        txn_ref=gateway_ref, now=now,
    )  # fmt: skip
    intent.status, intent.gateway_ref, intent.payment_id = "paid", gateway_ref, pay.id
    return pay


def fail_intent(session: Session, intent_id: str) -> None:
    intent = session.get(PaymentIntent, intent_id)
    if intent is not None and intent.status == "pending":
        intent.status = "failed"


# ---------------------------------------------------------------- scholarships


def scholarships_for(session: Session, student_id: int) -> list[dict]:
    rows = session.scalars(
        select(Scholarship).where(Scholarship.student_id == student_id)
        .order_by(Scholarship.created_at.desc(), Scholarship.id.desc())
    )  # fmt: skip
    return [
        {
            "id": s.id, "scheme": s.scheme, "year": s.academic_year, "status": s.status,
            "expected": s.amount_expected, "credited": s.amount_credited, "note": s.note,
            "history": s.history,
        }
        for s in rows
    ]  # fmt: skip


def track_scholarship(
    session: Session, who: Principal, student: Student, *, scheme: str, year: str,
    expected: int | None = None, note: str | None = None, now: datetime | None = None,
) -> Scholarship:  # fmt: skip
    if not who.has_role("accounts", "admin", "super_admin"):
        raise eng.NotAllowed("not allowed")
    now = now or datetime.now(UTC)
    if not (scheme or "").strip():
        raise FeeError("name the scheme")
    s = Scholarship(
        student_id=student.id, scheme=scheme.strip(), academic_year=year,
        amount_expected=expected, note=note, history=[
            {"at": now.isoformat(), "status": "applied", "by": who.key, "note": note}
        ],
    )  # fmt: skip
    session.add(s)
    session.flush()
    return s


def set_scholarship_status(
    session: Session, who: Principal, scholarship_id: int, status: str, *,
    note: str | None = None, credited: int | None = None, now: datetime | None = None,
) -> Scholarship:  # fmt: skip
    if not who.has_role("accounts", "admin", "super_admin"):
        raise eng.NotAllowed("not allowed")
    if status not in SCHOLARSHIP_STATES:
        raise FeeError(f"status must be one of {list(SCHOLARSHIP_STATES)}")
    now = now or datetime.now(UTC)
    s = session.scalars(
        select(Scholarship).where(Scholarship.id == scholarship_id).with_for_update()
    ).first()
    if s is None:
        raise FeeError("no such scholarship record")
    if status == "credited" and not credited:
        raise FeeError("enter the amount that was credited")
    if status == "documents_pending" and not (note or "").strip():
        raise FeeError("say which documents are missing")
    s.status, s.note = status, note
    if credited:
        s.amount_credited = credited
    s.history = [*s.history, {"at": now.isoformat(), "status": status, "by": who.key, "note": note}]
    student = session.get(Student, s.student_id)
    label = status.replace("_", " ")
    notify.enqueue(
        session, ("student", student.id), "scholarship.update",
        {"scheme": s.scheme, "status": label, "note": note or ""},
        channels=_channels(student), dedupe=f"sch{s.id}:{len(s.history)}",
    )  # fmt: skip
    audit.record(
        session, actor_kind=who.kind, actor_key=who.key, action="scholarship.status",
        object_type="scholarship", object_id=s.id, detail={"status": status}, at=now,
    )  # fmt: skip
    return s


# ---------------------------------------------------------------- the counter queue


def _avg_minutes(session: Session, purpose: str, today: date) -> float:
    since = datetime.combine(today - timedelta(days=7), datetime.min.time(), tzinfo=UTC)
    avg = session.scalar(
        select(func.avg(func.extract("epoch", QueueToken.served_at - QueueToken.called_at)))
        .where(QueueToken.purpose == purpose, QueueToken.status == "served",
               QueueToken.served_at >= since)
    )  # fmt: skip
    return max(1.0, float(avg) / 60) if avg else AVG_MINUTES_DEFAULT


def take_token(
    session: Session, student: Student, purpose: str, now: datetime | None = None
) -> QueueToken:
    now = now or datetime.now(UTC)
    if purpose not in QUEUE_PURPOSES:
        raise FeeError(f"purpose must be one of {sorted(QUEUE_PURPOSES)}")
    today = now.date()
    digest = hashlib.sha256(f"q:{purpose}:{today}".encode()).digest()
    lock = int.from_bytes(digest[:8], "big", signed=True)
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock})
    mine = session.scalars(
        select(QueueToken).where(
            QueueToken.student_id == student.id,
            QueueToken.purpose == purpose,
            QueueToken.day == today,
            QueueToken.status.in_(("waiting", "called")),
        )
    ).first()
    if mine:
        return mine  # tapping twice gives the same place in line, never a second one
    last = (
        session.scalar(
            select(func.max(QueueToken.number)).where(
                QueueToken.purpose == purpose, QueueToken.day == today
            )
        )
        or 0
    )
    if last >= QUEUE_CAPACITY:
        raise FeeError("the counter is full for today; please come tomorrow")
    token = QueueToken(
        purpose=purpose, day=today, number=last + 1, student_id=student.id, created_at=now
    )
    session.add(token)
    session.flush()
    return token


def token_status(session: Session, token: QueueToken) -> dict:
    ahead = 0
    if token.status == "waiting":
        ahead = (
            session.scalar(
                select(func.count()).where(
                    QueueToken.purpose == token.purpose,
                    QueueToken.day == token.day,
                    QueueToken.status == "waiting",
                    QueueToken.number < token.number,
                )
            )
            or 0
        )
    minutes = round(ahead * _avg_minutes(session, token.purpose, token.day))
    return {
        "id": token.id, "purpose": token.purpose, "number": token.number,
        "status": token.status, "ahead": ahead, "wait_minutes": minutes,
        "day": token.day.isoformat(),
    }  # fmt: skip


def my_tokens(session: Session, student_id: int, now: datetime | None = None) -> list[dict]:
    today = (now or datetime.now(UTC)).date()
    rows = session.scalars(
        select(QueueToken)
        .where(QueueToken.student_id == student_id, QueueToken.day == today)
        .order_by(QueueToken.id)
    )
    return [token_status(session, t) for t in rows]


def cancel_token(session: Session, student: Student, token_id: int) -> QueueToken:
    t = session.get(QueueToken, token_id)
    if t is None or t.student_id != student.id:
        raise FeeError("no such token")
    if t.status in ("waiting", "called"):
        t.status = "cancelled"
    return t


def _need_counter_staff(who: Principal) -> None:
    if not who.has_role("accounts", "clerk", "admin", "super_admin"):
        raise eng.NotAllowed("not allowed")


def call_next(
    session: Session, who: Principal, purpose: str, now: datetime | None = None
) -> QueueToken | None:
    """The clerk calls the next waiting student. The student three places behind is warned."""
    _need_counter_staff(who)
    now = now or datetime.now(UTC)
    today = now.date()
    # whoever was at the counter is finished (served) before the next is called
    for cur in session.scalars(
        select(QueueToken).where(
            QueueToken.purpose == purpose, QueueToken.day == today, QueueToken.status == "called"
        )
    ):
        cur.status, cur.served_at = "served", now
    nxt = session.scalars(
        select(QueueToken)
        .where(
            QueueToken.purpose == purpose, QueueToken.day == today, QueueToken.status == "waiting"
        )
        .order_by(QueueToken.number)
        .limit(1)
        .with_for_update(skip_locked=True)
    ).first()
    if nxt is None:
        return None
    nxt.status, nxt.called_at = "called", now
    student = session.get(Student, nxt.student_id)
    notify.enqueue(
        session, ("student", student.id), "queue.called",
        {"number": nxt.number, "purpose": purpose}, channels=_channels(student),
        dedupe=f"q{nxt.id}:called",
    )  # fmt: skip
    soon = session.scalars(
        select(QueueToken)
        .where(
            QueueToken.purpose == purpose,
            QueueToken.day == today,
            QueueToken.status == "waiting",
        )
        .order_by(QueueToken.number)
        .offset(2)
        .limit(1)
    ).first()
    if soon:
        s2 = session.get(Student, soon.student_id)
        notify.enqueue(
            session, ("student", s2.id), "queue.soon",
            {"number": soon.number, "purpose": purpose, "ahead": 3}, channels=_channels(s2),
            dedupe=f"q{soon.id}:soon",
        )  # fmt: skip
    return nxt


def finish_token(
    session: Session, who: Principal, token_id: int, outcome: str, now: datetime | None = None
) -> QueueToken:
    _need_counter_staff(who)
    if outcome not in ("served", "no_show"):
        raise FeeError("outcome must be served or no_show")
    t = session.get(QueueToken, token_id)
    if t is None or t.status not in ("called", "waiting"):
        raise FeeError("that token is not at the counter")
    t.status, t.served_at = outcome, now or datetime.now(UTC)
    return t


def board(session: Session, who: Principal, purpose: str, now: datetime | None = None) -> dict:
    _need_counter_staff(who)
    today = (now or datetime.now(UTC)).date()
    rows = session.execute(
        select(QueueToken, Student.full_name)
        .join(Student, Student.id == QueueToken.student_id)
        .where(QueueToken.purpose == purpose, QueueToken.day == today,
               QueueToken.status.in_(("waiting", "called")))
        .order_by(QueueToken.number)
    ).all()  # fmt: skip
    called = [r for r in rows if r[0].status == "called"]
    waiting = [r for r in rows if r[0].status == "waiting"]
    return {
        "purpose": purpose,
        "now_serving": [{"id": t.id, "number": t.number, "name": n} for t, n in called],
        "waiting": [{"id": t.id, "number": t.number, "name": n} for t, n in waiting[:10]],
        "waiting_count": len(waiting),
        "avg_minutes": round(_avg_minutes(session, purpose, today), 1),
    }  # fmt: skip


def student_lookup(session: Session, who: Principal, registration_no: str) -> Student:
    if not who.has_role("accounts", "admin", "super_admin", "principal", "clerk"):
        raise eng.NotAllowed("not allowed")
    s = session.scalar(
        select(Student).where(Student.registration_no == (registration_no or "").strip())
    )
    if s is None:
        raise FeeError("no student with that registration number")
    from app.services.privacy import log_access

    log_access(session, who, s, "fees and receipts")
    return s


def staff_name(session: Session, staff_id: int | None) -> str | None:
    s = session.get(Staff, staff_id) if staff_id else None
    return s.full_name if s else None
