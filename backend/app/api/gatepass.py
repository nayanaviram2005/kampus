from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi import Request as HttpRequest
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import client_key, get_session, settled_principal
from app.config import settings
from app.engine import idempotency
from app.engine import requests as eng
from app.models import Request
from app.security.principal import Principal
from app.security.ratelimit import RateLimiter
from app.services import gatepass as svc
from app.services import proxy
from app.workflows import gatepass as wf

router = APIRouter(tags=["gate pass"])
consent_limiter = RateLimiter(settings.login_requests_per_minute)


class NewPass(BaseModel):
    type: str = Field(max_length=12)
    from_at: datetime
    to_at: datetime
    destination: str = Field(max_length=120)
    reason: str = Field(max_length=500)
    on_behalf_of: str | None = Field(default=None, max_length=10)  # registration no.


class Action(BaseModel):
    action: str = Field(max_length=20)
    note: str | None = Field(default=None, max_length=1000)
    expected_version: int | None = None


class Scan(BaseModel):
    token: str = Field(max_length=200)


class Decision(BaseModel):
    approve: bool


def _summary(req: Request) -> dict:
    return {
        "reference": req.reference,
        "type": req.payload["type"],
        "destination": req.payload["destination"],
        "from_at": req.payload["from_at"],
        "to_at": req.payload["to_at"],
        "status": req.status,
        "hostel": req.payload["hostel"],
        "due_at": req.sla_due_at.isoformat() if req.sla_due_at else None,
        "escalation_level": req.escalation_level,
        "version": req.version,
    }


def _http(exc: eng.EngineError) -> HTTPException:
    code = {eng.NotAllowed: 403, eng.BadTransition: 409, eng.Conflict: 409}.get(type(exc), 422)
    return HTTPException(code, str(exc))


def _load(session: Session, who: Principal, reference: str) -> Request:
    req = session.scalar(select(Request).where(Request.reference == reference.upper()))
    if req is None or req.kind != wf.KIND or not svc.can_view(session, who, req):
        raise HTTPException(404, "not found")
    return req


@router.post("/api/gatepasses", status_code=201)
def request_pass(
    body: NewPass,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
    idempotency_key: str | None = Header(default=None, max_length=80),
) -> dict:
    def work() -> dict:
        student, filed_by = who, None
        if body.on_behalf_of:
            try:
                student, filed_by = proxy.student_principal(session, who, body.on_behalf_of), who
            except eng.NotAllowed:
                raise HTTPException(404, "not found") from None
        req = svc.request_pass(
            session, student, ptype=body.type, from_at=body.from_at, to_at=body.to_at,
            destination=body.destination, reason=body.reason, filed_by=filed_by,
        )  # fmt: skip
        return _summary(req)

    try:
        if idempotency_key:
            fp = idempotency.fingerprint("gatepass.create", body.model_dump(mode="json"))
            out, replayed = idempotency.run_once(session, who, idempotency_key, fp, work)
            return {**out, "replayed": replayed}
        return {**work(), "replayed": False}
    except idempotency.KeyReused:
        raise HTTPException(422, "idempotency key already used for a different request") from None
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.get("/api/gatepasses")
def list_passes(
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    rows = svc.list_for(
        session, who, status=status, limit=max(1, min(limit, 100)), offset=max(offset, 0)
    )
    return {"items": [_summary(r) for r in rows]}


@router.get("/api/gatepasses/{reference}")
def detail(
    reference: str,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    req = _load(session, who, reference)
    out = {
        **_summary(req),
        "reason": req.payload["reason"],
        "guardian_unreachable": req.payload.get("guardian_unreachable", False),
        "actions": eng.available_actions(session, who, req),
    }
    if who.kind == "student":  # only the owner ever receives the QR
        out["qr_token"] = svc.qr_token(req)
    return out


class Bulk(BaseModel):
    references: list[str] = Field(min_length=1, max_length=50)
    note: str | None = Field(default=None, max_length=1000)


@router.post("/api/gatepasses/bulk-approve")
def bulk_approve(
    body: Bulk,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    """Approve many waiting passes in one go. Each is judged on its own, so one the warden may
    not approve (another hostel, already decided) fails alone and the rest still go through."""
    if who.kind != "staff":
        raise HTTPException(403, "not allowed")
    results = []
    for ref in dict.fromkeys(r.upper() for r in body.references):
        try:
            req = _load(session, who, ref)
            with session.begin_nested():
                req = eng.transition(session, req.id, "approve", who, note=body.note)
            results.append({"reference": ref, "ok": True, "status": req.status})
        except HTTPException:
            results.append({"reference": ref, "ok": False, "error": "not found"})
        except eng.EngineError as exc:
            results.append({"reference": ref, "ok": False, "error": str(exc)})
    return {"results": results, "approved": sum(r["ok"] for r in results)}


@router.post("/api/gatepasses/{reference}/actions")
def act(
    reference: str,
    body: Action,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    if body.action in ("exit", "entry", "guardian_approve", "guardian_decline", "expire"):
        raise HTTPException(403, "that move happens by scanning or by the guardian link")
    req = _load(session, who, reference)
    try:
        req = eng.transition(session, req.id, body.action, who, note=body.note,
                             expected_version=body.expected_version)  # fmt: skip
    except eng.EngineError as exc:
        raise _http(exc) from None
    return _summary(req)


@router.post("/api/gate/scan")
def scan(
    body: Scan,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return svc.scan(session, who, body.token)
    except eng.EngineError as exc:
        raise _http(exc) from None


# ---- guardian consent: no login, so it is rate limited and answers vaguely ----


def _limit(request: HttpRequest) -> None:
    if not consent_limiter.allow(client_key(request)):
        raise HTTPException(429, "too many attempts", headers={"Retry-After": "60"})


@router.get("/api/guardian-consent/{token}")
def consent_preview(
    token: str, request: HttpRequest, session: Session = Depends(get_session, scope="function")
) -> dict:
    _limit(request)
    info = svc.consent_preview(session, token)
    if info is None:
        raise HTTPException(404, "this link is not valid any more")
    return info


@router.post("/api/guardian-consent/{token}")
def consent_decide(
    token: str,
    body: Decision,
    request: HttpRequest,
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    _limit(request)
    req = svc.guardian_decide(session, token, approve=body.approve)
    if req is None:
        raise HTTPException(404, "this link is not valid any more")
    return {"status": "thank you", "decision": "approved" if body.approve else "declined"}
