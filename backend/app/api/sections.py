# ruff: noqa: E501
"""Sections: the section hub, the service desk, charges (paid at Accounts), the Examination
section (backs and rechecks), charge rates and the Admin-Tech system page."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import sections as sec
from app.api.deps import get_session, settled_principal
from app.config import settings
from app.engine import audit
from app.engine import requests as eng
from app.models import (
    Notification,
    ServiceRequest,
    Staff,
    Student,
)
from app.models import (
    Request as EngineRequest,
)
from app.security.principal import Principal
from app.services import charges, qol
from app.services import exam_backs as eb
from app.services import servicedesk as desk

router = APIRouter(tags=["sections"])
_WHO, _DB = Depends(settled_principal), Depends(get_session, scope="function")


def _run(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except eng.EngineError as exc:
        code = 404 if str(exc) == "not found" else 403 if isinstance(exc, eng.NotAllowed) else 422
        raise HTTPException(code, str(exc)) from None


def _student(session: Session, who: Principal) -> Student:
    if who.kind != "student":
        raise HTTPException(403, "students only")
    return session.get(Student, who.id)


# ---------------------------------------------------------------- the hub


@router.get("/api/sections")
def hub(who: Principal = _WHO, session: Session = _DB) -> dict:
    out = {"sections": sec.view_for(who)}
    if who.kind == "staff":
        out["open"] = desk.counts(session, who)
    else:
        owing = charges.mine(session, who.id, only_open=True)
        out["owing"] = {"count": len(owing), "amount": sum(c["amount"] for c in owing)}
    return out


@router.get("/api/sections/{key}")
def section_page(key: str, who: Principal = _WHO, session: Session = _DB) -> dict:
    mine = next((s for s in sec.view_for(who) if s["key"] == key), None)
    if mine is None:
        raise HTTPException(404, "not found")
    types = [
        {**{k: c[k] for k in ("label", "blurb", "fee", "fields")}, "key": tk,
         "amount": _fee(session, c, who)}
        for tk, c in sec.CATALOG.items() if c["section"] == key
    ]  # fmt: skip
    out = {**mine, "types": types}
    if who.kind == "student":
        out["requests"] = desk.mine(session, session.get(Student, who.id), key)
    else:
        out["requests"] = desk.mine_staff(session, who, key)
        if sec.works_in(who, key):
            out["queue"] = desk.queue(session, who, key)
    out["notices"] = qol.section_notices(session, key)
    return out


def _fee(session: Session, cat: dict, who: Principal) -> int:
    if not cat["fee"]:
        return 0
    s = session.get(Student, who.id) if who.kind == "student" else None
    try:
        return charges.rate(session, cat["fee"], s)
    except eng.EngineError:
        return 0


# ---------------------------------------------------------------- the service desk


class ServiceIn(BaseModel):
    answers: dict = Field(default_factory=dict, max_length=30)


def _asker(session: Session, who: Principal):
    """Whoever is asking: the Student row for a student, the Principal for staff."""
    return session.get(Student, who.id) if who.kind == "student" else who


@router.post("/api/service/{type_key}", status_code=201)
def submit(type_key: str, body: ServiceIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    if who.kind == "staff":
        return _run(desk.submit_staff, session, who, type_key, body.answers)
    return _run(desk.submit, session, _student(session, who), type_key, body.answers)


@router.get("/api/service")
def my_requests(who: Principal = _WHO, session: Session = _DB) -> dict:
    if who.kind == "staff":
        return {"items": desk.mine_staff(session, who)}
    return {"items": desk.mine(session, _student(session, who))}


@router.post("/api/service/{req_id}/cancel")
def cancel_request(req_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(desk.cancel, session, _asker(session, who), req_id)


class ReplyIn(BaseModel):
    text: str = Field(max_length=400)


@router.post("/api/service/{req_id}/reply")
def reply_request(req_id: int, body: ReplyIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(desk.reply, session, _asker(session, who), req_id, body.text)


class ActIn(BaseModel):
    action: str = Field(max_length=12)
    note: str | None = Field(default=None, max_length=400)


@router.post("/api/service/{req_id}/act")
def act_request(req_id: int, body: ActIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(desk.act, session, who, req_id, body.action, body.note)


@router.get("/api/sections/{key}/queue")
def section_queue(key: str, status: str = "open", who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(desk.queue, session, who, key, status)}


@router.post("/api/service/{req_id}/reapply", status_code=201)
def reapply_request(req_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(desk.reapply, session, _asker(session, who), req_id)


class BulkIn(BaseModel):
    ids: list[int] = Field(max_length=50)
    action: str = Field(max_length=12)
    note: str | None = Field(default=None, max_length=400)


@router.post("/api/sections/{key}/bulk")
def section_bulk(key: str, body: BulkIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(desk.act_many, session, who, key, body.ids, body.action, body.note)


@router.get("/api/sections/{key}/queue.csv")
def section_queue_csv(key: str, status: str = "all", who: Principal = _WHO, session: Session = _DB) -> Response:
    data = _run(desk.queue_csv, session, who, key, status)
    return Response(data, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{key}-requests.csv"'})


# ---------------------------------------------------------------- charges: pay at Accounts, then back


@router.get("/api/charges")
def my_charges(who: Principal = _WHO, session: Session = _DB) -> dict:
    s = _student(session, who)
    return {"items": charges.mine(session, s.id)}


@router.get("/api/charges/{charge_id}")
def one_charge(charge_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    s = _student(session, who)
    return _run(lambda: charges.charge_dict(charges.get_for_student(session, s.id, charge_id)))


@router.post("/api/charges/{charge_id}/pay", status_code=201)
def pay_charge(charge_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    s = _student(session, who)
    if settings.app_env != "dev" and not settings.payment_gateway_url:
        raise HTTPException(503, "online payment is not available yet; pay at the accounts counter")
    it = _run(charges.start_intent, session, s, charge_id)
    base = settings.payment_gateway_url or "/pay"
    return {"intent_id": it.id, "amount": it.amount, "pay_url": f"{base}/{it.id}"}


@router.get("/api/counter/charges/{registration_no}")
def counter_charges(registration_no: str, who: Principal = _WHO, session: Session = _DB) -> dict:
    if not who.has_role("accounts", "admin", "super_admin"):
        raise HTTPException(403, "not allowed")
    s = session.scalar(select(Student).where(Student.registration_no == registration_no))
    if s is None:
        raise HTTPException(404, "not found")
    return {"name": s.full_name, "items": charges.open_for_counter(session, s.id)}


class CounterChargePay(BaseModel):
    registration_no: str = Field(max_length=10)
    charge_id: int
    mode: str = Field(max_length=10)
    txn_ref: str | None = Field(default=None, max_length=60)
    paid_by: str | None = Field(default=None, max_length=120)


@router.post("/api/counter/charges/pay", status_code=201)
def counter_pay_charge(body: CounterChargePay, who: Principal = _WHO, session: Session = _DB) -> dict:
    if not who.has_role("accounts", "admin", "super_admin"):
        raise HTTPException(403, "not allowed")
    s = session.scalar(select(Student).where(Student.registration_no == body.registration_no))
    if s is None:
        raise HTTPException(404, "not found")
    pay = _run(charges.record_payment, session, who, s, body.charge_id, mode=body.mode, txn_ref=body.txn_ref, paid_by=body.paid_by)
    return {"receipt_no": pay.receipt_no, "amount": pay.amount}


class RateIn(BaseModel):
    code: str = Field(max_length=30)
    amount: int = Field(ge=0, le=1_000_000)
    name: str | None = Field(default=None, max_length=100)
    branch_id: int | None = None
    admission_year: int | None = Field(default=None, ge=2000, le=2100)


@router.get("/api/rates")
def rates(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": charges.rates_table(session)}


@router.post("/api/rates", status_code=201)
def set_rate(body: RateIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    r = _run(charges.set_rate, session, who, code=body.code, amount=body.amount, name=body.name, branch_id=body.branch_id, admission_year=body.admission_year)
    return {"id": r.id, "code": r.code, "amount": r.amount}


# ---------------------------------------------------------------- Examination: backs and rechecks (student)


@router.get("/api/exam-section")
def exam_section(who: Principal = _WHO, session: Session = _DB) -> dict:
    return eb.my_exam_section(session, _student(session, who))


@router.get("/api/exam-section/recheck-subjects")
def recheck_subjects(who: Principal = _WHO, session: Session = _DB) -> dict:
    s = _student(session, who)
    subs = eb.result_subjects(session, s)
    return {"items": [{"code": c, "name": v["subject"], "semester": v["semester"], "marks": v["marks"], "out_of": v["out_of"], "grade": v["grade"]} for c, v in sorted(subs.items())]}


class BackIn(BaseModel):
    window_id: int
    codes: list[str] = Field(max_length=20)


@router.post("/api/exam-section/backs", status_code=201)
def register_backs(body: BackIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(eb.register_backs, session, _student(session, who), body.window_id, body.codes)


@router.post("/api/exam-section/backs/{reg_id}/cancel")
def cancel_back(reg_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    _run(eb.cancel_back, session, _student(session, who), reg_id)
    return {"ok": True}


class RecheckIn(BaseModel):
    window_id: int
    items: list[dict] = Field(max_length=20)


@router.post("/api/exam-section/rechecks", status_code=201)
def request_recheck(body: RecheckIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(eb.request_recheck, session, _student(session, who), body.window_id, body.items)


@router.post("/api/exam-section/rechecks/{charge_id}/cancel")
def cancel_recheck(charge_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    _run(eb.cancel_recheck, session, _student(session, who), charge_id)
    return {"ok": True}


# ---------------------------------------------------------------- Examination: the section's desk


class WindowIn(BaseModel):
    kind: str = Field(max_length=8)
    title: str = Field(max_length=120)
    academic_year: str = Field(max_length=9)
    opens_on: date
    closes_on: date
    exam_starts_on: date | None = None
    max_subjects: int = Field(default=10, ge=1, le=30)


@router.get("/api/exam-cell/windows")
def cell_windows(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": eb.windows(session)}


@router.post("/api/exam-cell/windows", status_code=201)
def cell_open_window(body: WindowIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    w = _run(eb.open_window, session, who, **body.model_dump())
    return eb._window_dict(w)


@router.post("/api/exam-cell/windows/{window_id}/close")
def cell_close_window(window_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return eb._window_dict(_run(eb.close_window, session, who, window_id))


@router.get("/api/exam-cell/backs/{window_id}")
def cell_backs(window_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(eb.back_summary, session, who, window_id)


@router.get("/api/exam-cell/backs/{window_id}/csv")
def cell_backs_csv(window_id: int, who: Principal = _WHO, session: Session = _DB) -> Response:
    data = _run(eb.back_csv, session, who, window_id)
    return Response(data, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="backs-{window_id}.csv"'})


class BackResultIn(BaseModel):
    code: str = Field(max_length=12)
    passed: bool


@router.post("/api/exam-cell/backs/registrations/{reg_id}/result")
def cell_back_result(reg_id: int, body: BackResultIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    _run(eb.record_back_result, session, who, reg_id, body.code, body.passed)
    return {"ok": True}


class BacklogIn(BaseModel):
    registration_no: str = Field(max_length=10)
    code: str = Field(max_length=12)
    name: str = Field(max_length=120)
    semester: int = Field(ge=1, le=8)


@router.post("/api/exam-cell/backlogs", status_code=201)
def cell_add_backlog(body: BacklogIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    b = _run(eb.add_backlog, session, who, body.registration_no, body.code, body.name, body.semester)
    return eb._backlog_dict(b)


@router.get("/api/exam-cell/rechecks")
def cell_rechecks(status: str = "paid", window_id: int | None = None, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(eb.recheck_queue, session, who, status, window_id)}


class RecheckResultIn(BaseModel):
    new_marks: int = Field(ge=0, le=1000)
    note: str | None = Field(default=None, max_length=300)


@router.post("/api/exam-cell/rechecks/{request_id}/result")
def cell_recheck_result(request_id: int, body: RecheckResultIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return eb._recheck_dict(session, _run(eb.record_recheck, session, who, request_id, body.new_marks, body.note))


@router.post("/api/exam-cell/rechecks/{request_id}/copy-ready")
def cell_copy_ready(request_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return eb._recheck_dict(session, _run(eb.mark_copy_ready, session, who, request_id))


# ---------------------------------------------------------------- Admin-Tech: the system page


@router.get("/api/system")
def system(who: Principal = _WHO, session: Session = _DB) -> dict:
    def n(model) -> int:
        return session.scalar(select(func.count()).select_from(model)) or 0

    pending = session.scalar(text("SELECT count(*) FROM notification WHERE status = 'pending'")) if _has(session, "notification") else None
    version = session.scalar(text("SELECT version_num FROM alembic_version")) if _has(session, "alembic_version") else None
    return {
        "environment": settings.app_env, "schema_version": version,
        "counts": {"students": n(Student), "staff": n(Staff), "requests": n(EngineRequest), "service_requests": n(ServiceRequest), "notifications": n(Notification)},
        "notifications_pending": pending,
        "payment_gateway": "configured" if settings.payment_gateway_url else "simulator",
    }  # fmt: skip


def _has(session: Session, table: str) -> bool:
    return bool(session.scalar(text("SELECT to_regclass(:t) IS NOT NULL"), {"t": table}))


@router.post("/api/system/verify-audit")
def verify_audit(request: Request, who: Principal = _WHO, session: Session = _DB) -> dict:
    rep = audit.verify_chain(session)
    return {"ok": rep.ok, "checked": rep.checked, "first_bad_id": rep.first_bad_id, "reason": rep.reason}


# ---------------------------------------------------------------- quality of life


@router.get("/api/me/id-card")
def my_id_card(who: Principal = _WHO, session: Session = _DB) -> dict:
    return qol.id_card(session, who)


@router.get("/api/id/verify/{code}")
def verify_id_card(code: str, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(qol.verify_id, session, who, code)


@router.get("/api/me/wallet")
def my_wallet(who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(qol.wallet, session, who)


@router.get("/api/search")
def search_all(q: str = "", who: Principal = _WHO, session: Session = _DB) -> dict:
    return qol.search(session, who, q)


class NoticeIn(BaseModel):
    title: str = Field(max_length=120)
    body: str = Field(max_length=2000)


@router.get("/api/sections/{key}/notices")
def list_section_notices(key: str, who: Principal = _WHO, session: Session = _DB) -> dict:
    if key not in sec.SECTIONS:
        raise HTTPException(404, "not found")
    return {"items": qol.section_notices(session, key, 30)}


@router.post("/api/sections/{key}/notices", status_code=201)
def post_section_notice(key: str, body: NoticeIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(qol.post_notice, session, who, key, body.title, body.body)
