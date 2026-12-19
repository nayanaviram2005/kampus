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
from app.models import Request, Student
from app.security.principal import Principal
from app.security.ratelimit import RateLimiter
from app.services import certificates as svc
from app.services import certpdf, fees
from app.workflows import certificate as wf

router = APIRouter(tags=["certificates"])
verify_limiter = RateLimiter(settings.login_requests_per_minute * 3)


class NewCertificate(BaseModel):
    type: str = Field(max_length=20)
    purpose: str = Field(max_length=300)
    copies: int = 1


class Action(BaseModel):
    action: str = Field(max_length=24)
    note: str | None = Field(default=None, max_length=1000)
    expected_version: int | None = None


def _summary(req: Request) -> dict:
    return {
        "reference": req.reference,
        "type": req.payload["type"],
        "title": svc.TYPE_NAMES[req.payload["type"]],
        "purpose": req.payload["purpose"],
        "status": req.status,
        "created_at": req.created_at.isoformat(),
        "due_at": req.sla_due_at.isoformat() if req.sla_due_at else None,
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


@router.post("/api/certificates", status_code=201)
def request_certificate(
    body: NewCertificate,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
    idempotency_key: str | None = Header(default=None, max_length=80),
) -> dict:
    def work() -> dict:
        return _summary(
            svc.request_certificate(
                session, who, ctype=body.type, purpose=body.purpose, copies=body.copies
            )  # fmt: skip
        )

    try:
        if idempotency_key:
            fp = idempotency.fingerprint("certificate.create", body.model_dump())
            out, replayed = idempotency.run_once(session, who, idempotency_key, fp, work)
            return {**out, "replayed": replayed}
        return {**work(), "replayed": False}
    except idempotency.KeyReused:
        raise HTTPException(422, "idempotency key already used for a different request") from None
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.get("/api/certificates")
def list_certificates(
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


class SignBatch(BaseModel):
    references: list[str] = Field(min_length=1, max_length=50)


@router.get("/api/certificates/to-sign")
def to_sign(
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    out = []
    for r in svc.to_sign(session, who):
        stu = session.get(Student, r.requester_student_id)
        out.append({**_summary(r), "student": stu.full_name, "registration_no": stu.registration_no,
                    "branch": stu.branch.name})  # fmt: skip
    return {"items": out}


@router.post("/api/certificates/sign-batch")
def sign_batch(
    body: SignBatch,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    """Sign many letters in one go. Each is checked on its own: one that cannot be signed
    (the student still owes money, say) is reported and the rest go through."""
    done, failed = [], []
    for ref in dict.fromkeys(r.upper() for r in body.references):
        try:
            req = _load(session, who, ref)
            eng.transition(session, req.id, "issue", who)
            done.append(ref)
        except HTTPException:
            failed.append({"reference": ref, "reason": "not found"})
        except eng.EngineError as exc:
            failed.append({"reference": ref, "reason": str(exc)})
    return {"signed": done, "failed": failed}


@router.get("/api/certificates/{reference}")
def detail(
    reference: str,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    req = _load(session, who, reference)
    out = {**_summary(req), "actions": eng.available_actions(session, who, req)}
    if req.payload["type"] == "no_dues" and who.kind == "staff":
        out["outstanding_inr"] = wf.outstanding(session, req.requester_student_id)
    return out


@router.get("/api/certificates/{reference}/document")
def document(
    reference: str,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    doc = svc.document(session, _load(session, who, reference))
    if doc is None:
        raise HTTPException(409, "the certificate has not been issued")
    return doc


@router.get("/api/certificates/{reference}/pdf")
def pdf(
    reference: str,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> Response:
    doc = svc.document(session, _load(session, who, reference))
    if doc is None:
        raise HTTPException(409, "the certificate has not been issued")
    url = f"{settings.public_base_url.rstrip('/')}/verify/{quote(doc['verify_code'], safe='')}"
    return Response(
        certpdf.render(doc, url),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{doc["certificate_no"]}.pdf"'},
    )


@router.post("/api/certificates/{reference}/actions")
def act(
    reference: str,
    body: Action,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    req = _load(session, who, reference)
    try:
        if body.action == "provide_info":
            req = svc.provide_info(session, who, req, body.note or "")
        else:
            req = eng.transition(session, req.id, body.action, who, note=body.note,
                                 expected_version=body.expected_version)  # fmt: skip
    except eng.EngineError as exc:
        raise _http(exc) from None
    return _summary(req)


@router.get("/api/verify/{code}")
def verify(
    code: str, request: HttpRequest, session: Session = Depends(get_session, scope="function")
) -> dict:
    """Public: anyone holding a printed certificate can check it. No login, so rate limited."""
    if not verify_limiter.allow(client_key(request)):
        raise HTTPException(429, "too many checks, wait a minute", headers={"Retry-After": "60"})
    if code.startswith("RC1."):  # a fee receipt, not a certificate
        return fees.verify_receipt(session, code)
    if code.startswith("VC1."):  # NSS, NCC or sports completion
        from app.services import activities

        return activities.verify_certificate(session, code)
    return svc.verify(session, code)
