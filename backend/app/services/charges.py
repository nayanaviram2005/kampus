# ruff: noqa: E501
"""Charges: money a section asks of a student, paid at Accounts, then back to the section.

The section creates a charge (with the page to return to). The student or the accounts counter
pays it exactly like a fee: online through the same gateway, or in cash at the counter, and the
receipt is the same kind of receipt. When it is paid, the section that asked is told so it can
carry on (confirm a back-paper registration, start a recheck, process an ID card).
Rates are data, edited by the administration, because they change every year and course.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import ChargeRate, Payment, PaymentIntent, SectionCharge, Student
from app.models.services import PAY_MODES
from app.notify import service as notify
from app.notify.service import channels_for as _channels_for
from app.security import qr
from app.security.principal import Principal

STAFF_MODES = {"cash", "dd", "challan", "upi", "card"}
INTENT_MINUTES = 30

# code -> (name, section, rupees). Used when no row has been entered by the administration.
DEFAULT_RATES: dict[str, tuple[str, str, int]] = {
    "back_exam": ("Back paper, per subject", "exams", 200),
    "recheck": ("Recheck, per subject", "exams", 500),
    "recheck_copy": ("Recheck and photocopy, per subject", "exams", 560),
    "id_card_new": ("New ID card", "admin_office", 0),
    "id_card_lost": ("Replacement ID card", "admin_office", 100),
    "duplicate_marksheet": ("Duplicate marksheet", "exams", 200),
    "migration_cert": ("Migration certificate", "admin_office", 300),
    "character_cert": ("Character certificate", "admin_office", 100),
    "bus_pass": ("Bus pass renewal", "transport", 0),
    "parking_permit": ("Parking permit", "transport", 100),
}


class ChargeError(eng.EngineError):
    pass


# paid-handlers, filled in by the sections that raise charges
_on_paid: dict[str, Callable[[Session, SectionCharge], None]] = {}


def on_paid(kind: str):
    def deco(fn):
        _on_paid[kind] = fn
        return fn

    return deco


def rate(session: Session, code: str, student: Student | None = None) -> int:
    """The rupees for one unit of `code`: the most specific active rate, else the default."""
    rows = list(
        session.scalars(select(ChargeRate).where(ChargeRate.code == code, ChargeRate.active))
    )
    best, best_score = None, -1
    for r in rows:
        if r.branch_id is not None and (student is None or student.branch_id != r.branch_id):
            continue
        if r.admission_year is not None and (
            student is None or student.first_admission_date.year != r.admission_year
        ):
            continue
        score = (2 if r.branch_id is not None else 0) + (1 if r.admission_year is not None else 0)
        if score > best_score:
            best, best_score = r, score
    if best is not None:
        return best.amount
    if code in DEFAULT_RATES:
        return DEFAULT_RATES[code][2]
    raise ChargeError(f"no charge is set for {code}")


def rates_table(session: Session) -> list[dict]:
    seen = {r.code for r in session.scalars(select(ChargeRate).where(ChargeRate.active))}
    out = [
        {"id": r.id, "code": r.code, "name": r.name, "section": r.section, "amount": r.amount,
         "branch_id": r.branch_id, "admission_year": r.admission_year, "default": False}
        for r in session.scalars(select(ChargeRate).order_by(ChargeRate.code, ChargeRate.id))
    ]  # fmt: skip
    out += [
        {"id": None, "code": c, "name": n, "section": s, "amount": a, "branch_id": None,
         "admission_year": None, "default": True}
        for c, (n, s, a) in DEFAULT_RATES.items() if c not in seen
    ]  # fmt: skip
    return sorted(out, key=lambda x: (x["section"], x["code"]))


def set_rate(
    session: Session, who: Principal, *, code: str, amount: int, name: str | None = None,
    branch_id: int | None = None, admission_year: int | None = None,
) -> ChargeRate:  # fmt: skip
    if not who.has_role("accounts", "admin", "super_admin", "principal"):
        raise eng.NotAllowed("only Accounts or the administration sets charges")
    if not isinstance(amount, int) or amount < 0:
        raise ChargeError("the amount must be a whole number of rupees, zero or more")
    default = DEFAULT_RATES.get(code)
    if default is None and not name:
        raise ChargeError("give a name for a new charge")
    row = session.scalar(
        select(ChargeRate).where(
            ChargeRate.code == code,
            ChargeRate.branch_id.is_(branch_id) if branch_id is None else ChargeRate.branch_id == branch_id,
            ChargeRate.admission_year.is_(admission_year) if admission_year is None else ChargeRate.admission_year == admission_year,
        )
    )  # fmt: skip
    if row is None:
        row = ChargeRate(
            code=code, name=name or default[0], section=default[1] if default else "accounts",
            amount=amount, branch_id=branch_id, admission_year=admission_year,
        )  # fmt: skip
        session.add(row)
    else:
        row.amount, row.active = amount, True
        if name:
            row.name = name
    session.flush()
    audit.record(
        session, actor_kind=who.kind, actor_key=who.key, action="charge.rate_set",
        object_type="charge_rate", object_id=code,
        detail={"amount": amount, "branch_id": branch_id, "admission_year": admission_year},
    )  # fmt: skip
    return row


def _channels(student: Student) -> tuple[str, ...]:
    return _channels_for(student)


def create(
    session: Session, student: Student, *, section: str, kind: str, description: str,
    lines: list[dict], return_path: str, source_type: str, source_id: int,
) -> SectionCharge:  # fmt: skip
    total = sum(int(x["amount"]) for x in lines)
    if total <= 0:
        raise ChargeError("nothing to pay")
    c = SectionCharge(
        student_id=student.id, section=section, kind=kind, description=description[:200],
        lines=lines, amount=total, return_path=return_path, source_type=source_type,
        source_id=source_id,
    )  # fmt: skip
    session.add(c)
    session.flush()
    return c


def charge_dict(c: SectionCharge) -> dict:
    return {
        "id": c.id, "section": c.section, "kind": c.kind, "description": c.description,
        "lines": c.lines, "amount": c.amount, "status": c.status, "return_path": c.return_path,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "paid_at": c.paid_at.isoformat() if c.paid_at else None,
    }  # fmt: skip


def mine(session: Session, student_id: int, only_open: bool = False) -> list[dict]:
    stmt = select(SectionCharge).where(SectionCharge.student_id == student_id)
    if only_open:
        stmt = stmt.where(SectionCharge.status == "awaiting")
    return [charge_dict(c) for c in session.scalars(stmt.order_by(SectionCharge.id.desc()))]


def get_for_student(session: Session, student_id: int, charge_id: int) -> SectionCharge:
    c = session.get(SectionCharge, charge_id)
    if c is None or c.student_id != student_id:
        raise ChargeError("no such charge")
    return c


def start_intent(session: Session, student: Student, charge_id: int) -> PaymentIntent:
    c = get_for_student(session, student.id, charge_id)
    if c.status != "awaiting":
        raise ChargeError("this charge is no longer waiting for payment")
    it = PaymentIntent(
        id=uuid.uuid4().hex, student_id=student.id, due_id=None, charge_id=c.id, amount=c.amount,
        expires_at=datetime.now(UTC) + timedelta(minutes=INTENT_MINUTES),
    )  # fmt: skip
    session.add(it)
    session.flush()
    return it


def record_payment(
    session: Session, staff: Principal | None, student: Student, charge_id: int, *, mode: str,
    txn_ref: str | None = None, paid_by: str | None = None, now: datetime | None = None,
) -> Payment:  # fmt: skip
    """Take the whole charge (a charge is paid in one go). `staff` is None for a gateway payment."""
    now = now or datetime.now(UTC)
    if mode not in PAY_MODES:
        raise ChargeError(f"payment mode must be one of {sorted(PAY_MODES)}")
    if staff is not None and mode not in STAFF_MODES:
        raise ChargeError("online payments are made by the student, not entered by staff")
    txn_ref = (txn_ref or "").strip() or None
    if mode in ("dd", "challan", "upi", "card", "online") and txn_ref is None:
        raise ChargeError("enter the transaction, DD or challan number")
    c = session.scalars(
        select(SectionCharge).where(SectionCharge.id == charge_id).with_for_update()
    ).first()
    if c is None or c.student_id != student.id:
        raise ChargeError("that charge is not due from this student")
    if c.status != "awaiting":
        raise ChargeError("this charge has already been settled")
    seq = session.scalar(text("SELECT nextval('receipt_seq')"))
    receipt_no = f"RCP-{now.year}-{seq:06d}"
    pay = Payment(
        receipt_no=receipt_no, student_id=student.id, due_id=None, charge_id=c.id, amount=c.amount,
        mode=mode, txn_ref=txn_ref, paid_by=(paid_by or "").strip() or None,
        received_by_staff_id=staff.id if staff else None, paid_at=now,
        verify_code=qr.issue_receipt(receipt_no, now),
    )  # fmt: skip
    try:
        with session.begin_nested():
            session.add(pay)
            session.flush()
    except IntegrityError:
        raise ChargeError("this transaction number has already been recorded") from None
    c.status, c.payment_id, c.paid_at = "paid", pay.id, now
    audit.record(
        session, actor_kind=staff.kind if staff else "system",
        actor_key=staff.key if staff else mode, action="charge.paid", object_type="payment",
        object_id=receipt_no,
        detail={"student": student.registration_no, "amount": c.amount, "mode": mode,
                "charge": c.id, "section": c.section, "kind": c.kind}, at=now,
    )  # fmt: skip
    notify.enqueue(
        session, ("student", student.id), "payment.received",
        {"amount": c.amount, "head": c.description, "receipt": receipt_no},
        channels=_channels(student), dedupe=f"{receipt_no}:received",
    )  # fmt: skip
    handler = _on_paid.get(c.kind)
    if handler:
        handler(session, c)
    return pay


def reverse(session: Session, pay: Payment) -> None:
    """A charge payment was reversed: the charge waits for payment again, the request is paused."""
    c = session.get(SectionCharge, pay.charge_id)
    if c is None or c.status != "paid":
        return
    c.status, c.payment_id, c.paid_at = "awaiting", None, None
    handler = _on_paid.get(c.kind + ":reversed")
    if handler:
        handler(session, c)


def cancel(session: Session, charge: SectionCharge) -> None:
    if charge.status == "paid":
        raise ChargeError("this charge is already paid; ask Accounts for a refund")
    charge.status = "cancelled"


def open_for_counter(session: Session, student_id: int) -> list[dict]:
    return mine(session, student_id, only_open=True)
