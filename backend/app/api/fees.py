"""Fees, receipts, the counter queue, scholarships and money requests."""

import hashlib
import hmac
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from fastapi import Request as HttpRequest
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import client_key, get_session, settled_principal
from app.config import settings
from app.engine import idempotency
from app.engine import requests as eng
from app.models import College, Payment, Request, Student
from app.security.principal import Principal
from app.security.ratelimit import RateLimiter
from app.services import certpdf, fees
from app.services import finance_requests as fr
from app.workflows import finance as wf

router = APIRouter(tags=["fees"])
webhook_limiter = RateLimiter(120)


def _http(exc: eng.EngineError) -> HTTPException:
    code = {eng.NotAllowed: 403, eng.BadTransition: 409, eng.Conflict: 409}.get(type(exc), 422)
    return HTTPException(code, str(exc))


def _student(session: Session, who: Principal) -> Student:
    if who.kind != "student":
        raise HTTPException(403, "students only")
    return session.get(Student, who.id)


def _cashier(who: Principal) -> None:
    if not who.has_role("accounts", "admin", "super_admin"):
        raise HTTPException(403, "not allowed")


def _once(session, who, key, name, body, work):
    """Run `work` once per idempotency key; a retry returns the first result."""
    if not key:
        return {**work(), "replayed": False}
    fp = idempotency.fingerprint(name, body)
    try:
        out, replayed = idempotency.run_once(session, who, key, fp, work)
    except idempotency.KeyReused:
        raise HTTPException(422, "idempotency key already used for a different request") from None
    return {**out, "replayed": replayed}


# ---------------------------------------------------------------- the student's view


@router.get("/api/fees")
def my_fees(
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    s = _student(session, who)
    return {
        **fees.dues_view(session, s.id),
        "receipts": fees.receipts_for(session, s.id),
        "scholarships": fees.scholarships_for(session, s.id),
        "tokens": fees.my_tokens(session, s.id),
    }


class PayIn(BaseModel):
    due_id: int
    amount: int = Field(gt=0, le=10_000_000)


@router.post("/api/fees/pay", status_code=201)
def start_payment(
    body: PayIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    s = _student(session, who)
    if settings.app_env != "dev" and not settings.payment_gateway_url:
        raise HTTPException(503, "online payment is not available yet; pay at the accounts counter")
    try:
        intent = fees.start_intent(session, s, body.due_id, body.amount)
    except eng.EngineError as exc:
        raise _http(exc) from None
    base = settings.payment_gateway_url or "/pay"
    return {"intent_id": intent.id, "amount": intent.amount, "pay_url": f"{base}/{intent.id}"}


@router.get("/api/fees/intents/{intent_id}")
def intent_status(
    intent_id: str,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    from app.models import PaymentIntent

    it = session.get(PaymentIntent, intent_id)
    if it is None or who.kind != "student" or it.student_id != who.id:
        raise HTTPException(404, "not found")
    out = {"status": it.status, "amount": it.amount}
    if it.charge_id:
        from app.models import SectionCharge  # noqa: PLC0415

        ch = session.get(SectionCharge, it.charge_id)
        out.update(description=ch.description, return_path=ch.return_path, section=ch.section)
    if it.payment_id:
        out["receipt_no"] = session.get(Payment, it.payment_id).receipt_no
    return out


class WebhookIn(BaseModel):
    intent_id: str = Field(max_length=40)
    gateway_ref: str = Field(max_length=60)
    status: str = Field(max_length=10)


@router.post("/api/payments/webhook")
async def payment_webhook(
    request: HttpRequest,
    session: Session = Depends(get_session, scope="function"),
    x_gateway_signature: str | None = Header(default=None),
) -> dict:
    """The gateway reports a finished payment. Signed with a shared secret; a repeat is harmless."""
    if not webhook_limiter.allow(client_key(request)):
        raise HTTPException(429, "slow down")
    raw = await request.body()
    secret = settings.payment_webhook_secret
    if not secret and settings.app_env != "dev":
        raise HTTPException(404, "not found")  # not configured: behave as if it did not exist
    if secret:
        want = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        if not x_gateway_signature or not hmac.compare_digest(want, x_gateway_signature):
            raise HTTPException(404, "not found")
    try:
        body = WebhookIn.model_validate_json(raw)
    except ValueError:
        raise HTTPException(422, "bad request") from None
    try:
        if body.status == "paid":
            pay = fees.confirm_intent(session, body.intent_id, body.gateway_ref)
            return {"status": "paid", "receipt_no": pay.receipt_no}
        fees.fail_intent(session, body.intent_id)
        return {"status": "failed"}
    except eng.EngineError as exc:
        raise _http(exc) from None


class SimIn(BaseModel):
    outcome: str = Field(pattern="^(paid|failed)$")


@router.post("/api/dev/pay/{intent_id}")
def simulate_gateway(
    intent_id: str, body: SimIn, session: Session = Depends(get_session, scope="function")
) -> dict:
    """Development only: stands in for the bank page, so the whole flow can be tried."""
    if settings.app_env != "dev":
        raise HTTPException(404, "not found")
    try:
        if body.outcome == "paid":
            pay = fees.confirm_intent(session, intent_id, f"SIM-{intent_id[:12]}")
            return {"status": "paid", "receipt_no": pay.receipt_no}
        fees.fail_intent(session, intent_id)
        return {"status": "failed"}
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.get("/api/receipts/{receipt_no}/pdf")
def receipt_pdf(
    receipt_no: str,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> Response:
    found = fees.receipt_for(session, who, receipt_no)
    if found is None:
        raise HTTPException(404, "not found")
    pay, student = found
    code = student.registration_no[4:7]
    college = session.scalar(select(College.name).where(College.code == code))
    doc = {
        **fees._payment_dict(session, pay), "student": student.full_name,
        "registration_no": student.registration_no, "college": college,
    }  # fmt: skip
    url = f"{settings.public_base_url.rstrip('/')}/verify/{quote(pay.verify_code, safe='')}"
    return Response(
        certpdf.render_receipt(doc, url),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{pay.receipt_no}.pdf"'},
    )


# ---------------------------------------------------------------- the counter queue


class TokenIn(BaseModel):
    purpose: str = Field(max_length=16)


@router.post("/api/queue/tokens", status_code=201)
def take_token(
    body: TokenIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    s = _student(session, who)
    try:
        return fees.token_status(session, fees.take_token(session, s, body.purpose))
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.get("/api/queue/mine")
def my_tokens(
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    return {"items": fees.my_tokens(session, _student(session, who).id)}


@router.post("/api/queue/tokens/{token_id}/cancel")
def cancel_token(
    token_id: int,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        token = fees.cancel_token(session, _student(session, who), token_id)
        return fees.token_status(session, token)
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.get("/api/queue/board")
def queue_board(
    purpose: str = "fees",
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return fees.board(session, who, purpose)
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.post("/api/queue/next")
def queue_next(
    body: TokenIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        t = fees.call_next(session, who, body.purpose)
    except eng.EngineError as exc:
        raise _http(exc) from None
    return {"called": None if t is None else {"id": t.id, "number": t.number}}


class FinishIn(BaseModel):
    outcome: str = Field(max_length=10)


@router.post("/api/queue/tokens/{token_id}/finish")
def finish_token(
    token_id: int,
    body: FinishIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        t = fees.finish_token(session, who, token_id, body.outcome)
    except eng.EngineError as exc:
        raise _http(exc) from None
    return {"status": t.status}


# ---------------------------------------------------------------- the accounts counter (staff)


@router.get("/api/counter/student/{registration_no}")
def counter_student(
    registration_no: str,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        s = fees.student_lookup(session, who, registration_no)
    except eng.EngineError as exc:
        raise _http(exc) from None
    return {
        "registration_no": s.registration_no, "name": s.full_name,
        "residence": s.residence_type, **fees.dues_view(session, s.id),
        "receipts": fees.receipts_for(session, s.id, 10),
        "scholarships": fees.scholarships_for(session, s.id),
    }  # fmt: skip


class CounterPay(BaseModel):
    registration_no: str = Field(max_length=10)
    due_id: int
    amount: int = Field(gt=0, le=10_000_000)
    mode: str = Field(max_length=10)
    txn_ref: str | None = Field(default=None, max_length=60)
    paid_by: str | None = Field(default=None, max_length=120)


@router.post("/api/counter/payments", status_code=201)
def counter_payment(
    body: CounterPay,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
    idempotency_key: str | None = Header(default=None, max_length=80),
) -> dict:
    _cashier(who)

    def work() -> dict:
        s = fees.student_lookup(session, who, body.registration_no)
        pay = fees.record_payment(
            session, who, s, due_id=body.due_id, amount=body.amount, mode=body.mode,
            txn_ref=body.txn_ref, paid_by=body.paid_by,
        )  # fmt: skip
        return fees._payment_dict(session, pay)

    try:
        return _once(session, who, idempotency_key, "payment.create", body.model_dump(), work)
    except eng.EngineError as exc:
        raise _http(exc) from None


class ReverseIn(BaseModel):
    note: str = Field(max_length=300)


@router.post("/api/counter/payments/{receipt_no}/reverse")
def counter_reverse(
    receipt_no: str,
    body: ReverseIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        pay = fees.reverse_payment(session, who, receipt_no, body.note)
        return fees._payment_dict(session, pay)
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.get("/api/counter/daybook")
def daybook(
    day: str | None = None,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    """The day's collection by mode, and every receipt: what the clerk balances the cash against."""
    _cashier(who)
    try:
        d = datetime.fromisoformat(day).date() if day else datetime.now(UTC).date()
    except ValueError:
        raise HTTPException(422, "day must look like 2026-12-06") from None
    start = datetime(d.year, d.month, d.day, tzinfo=UTC)
    rows = session.scalars(
        select(Payment)
        .where(Payment.paid_at >= start, Payment.paid_at < start + timedelta(days=1))
        .order_by(Payment.id)
    ).all()
    ok = [p for p in rows if p.status == "recorded"]
    by_mode: dict[str, int] = {}
    for p in ok:
        by_mode[p.mode] = by_mode.get(p.mode, 0) + p.amount
    return {
        "day": d.isoformat(), "count": len(ok), "total": sum(p.amount for p in ok),
        "by_mode": by_mode, "reversed": len(rows) - len(ok),
        "receipts": [
            {**fees._payment_dict(session, p),
             "by": fees.staff_name(session, p.received_by_staff_id) or "online"}
            for p in rows
        ],
    }  # fmt: skip


class SchemeIn(BaseModel):
    registration_no: str = Field(max_length=10)
    scheme: str = Field(max_length=120)
    year: str = Field(max_length=9)
    expected: int | None = Field(default=None, ge=0)
    note: str | None = Field(default=None, max_length=300)


@router.post("/api/counter/scholarships", status_code=201)
def add_scholarship(
    body: SchemeIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        s = fees.student_lookup(session, who, body.registration_no)
        sch = fees.track_scholarship(
            session, who, s, scheme=body.scheme, year=body.year, expected=body.expected,
            note=body.note,
        )  # fmt: skip
    except eng.EngineError as exc:
        raise _http(exc) from None
    return {"id": sch.id, "status": sch.status}


class SchemeStatus(BaseModel):
    status: str = Field(max_length=18)
    note: str | None = Field(default=None, max_length=300)
    credited: int | None = Field(default=None, ge=1)


@router.post("/api/scholarships/{scholarship_id}/status")
def scholarship_status(
    scholarship_id: int,
    body: SchemeStatus,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        s = fees.set_scholarship_status(
            session, who, scholarship_id, body.status, note=body.note, credited=body.credited
        )
    except eng.EngineError as exc:
        raise _http(exc) from None
    return {"id": s.id, "status": s.status}


# ---------------------------------------------------------------- money requests (finance)


class NewFinance(BaseModel):
    type: str = Field(max_length=20)
    reason: str = Field(max_length=500)
    amount: int | None = Field(default=None, gt=0, le=10_000_000)
    due_id: int | None = None
    txn_ref: str | None = Field(default=None, max_length=60)


class FinAction(BaseModel):
    action: str = Field(max_length=20)
    note: str | None = Field(default=None, max_length=1000)
    expected_version: int | None = None


def _fin_summary(session: Session, req: Request) -> dict:
    return {
        "reference": req.reference, "type": req.payload["type"],
        "title": wf.TYPES[req.payload["type"]][0], "reason": req.payload["reason"],
        "amount": req.payload.get("amount"), "status": req.status,
        "created_at": req.created_at.isoformat(), "version": req.version,
        "due_at": req.sla_due_at.isoformat() if req.sla_due_at else None,
    }  # fmt: skip


def _fin_load(session: Session, who: Principal, reference: str) -> Request:
    req = session.scalar(select(Request).where(Request.reference == reference.upper()))
    if req is None or req.kind != wf.KIND or not fr.can_view(session, who, req):
        raise HTTPException(404, "not found")
    return req


@router.post("/api/finance", status_code=201)
def new_finance(
    body: NewFinance,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
    idempotency_key: str | None = Header(default=None, max_length=80),
) -> dict:
    def work() -> dict:
        req = fr.create(
            session, who, ftype=body.type, reason=body.reason, amount=body.amount,
            due_id=body.due_id, txn_ref=body.txn_ref,
        )  # fmt: skip
        return _fin_summary(session, req)

    try:
        return _once(session, who, idempotency_key, "finance.create", body.model_dump(), work)
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.get("/api/finance")
def list_finance(
    status: str | None = None,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    rows = fr.list_for(session, who, status=status)
    return {"items": [_fin_summary(session, r) for r in rows]}


@router.get("/api/finance/{reference}")
def finance_detail(
    reference: str,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    req = _fin_load(session, who, reference)
    out = {**_fin_summary(session, req), "actions": eng.available_actions(session, who, req)}
    if who.kind == "staff":
        stu = fr.student_of(session, req)
        out["student"] = {"name": stu.full_name, "registration_no": stu.registration_no}
        out["due_id"] = req.payload.get("due_id")
        out["txn_ref"] = req.payload.get("txn_ref")
    return out


@router.post("/api/finance/{reference}/actions")
def finance_act(
    reference: str,
    body: FinAction,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    req = _fin_load(session, who, reference)
    try:
        if body.action == "provide_info":
            req = fr.provide_info(session, who, req, body.note or "")
        else:
            req = eng.transition(session, req.id, body.action, who, note=body.note,
                                 expected_version=body.expected_version)  # fmt: skip
    except eng.EngineError as exc:
        raise _http(exc) from None
    return _fin_summary(session, req)
