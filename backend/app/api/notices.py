from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_session, settled_principal
from app.engine import idempotency
from app.engine import requests as eng
from app.models import Notice
from app.security.principal import Principal
from app.services import notices as svc

router = APIRouter(prefix="/api/notices", tags=["notices"])


class NewNotice(BaseModel):
    title: str = Field(max_length=160)
    body: str = Field(max_length=5000)
    title_or: str | None = Field(default=None, max_length=160)
    body_or: str | None = Field(default=None, max_length=5000)
    audience: svc.Audience
    priority: str = Field(default="normal", max_length=10)
    requires_ack: bool = False
    publish_at: datetime | None = None
    expires_at: datetime | None = None
    send_now: bool = False


def _http(exc: eng.EngineError) -> HTTPException:
    code = {eng.NotAllowed: 403, eng.BadTransition: 409, eng.Conflict: 409}.get(type(exc), 422)
    return HTTPException(code, str(exc))


def _brief(n: Notice) -> dict:
    return {
        "id": n.id, "title": n.title, "status": n.status, "priority": n.priority,
        "audience_size": n.audience_size, "requires_ack": n.requires_ack,
        "publish_at": n.publish_at.isoformat() if n.publish_at else None,
        "published_at": n.published_at.isoformat() if n.published_at else None,
    }  # fmt: skip


@router.post("/preview")
def preview(
    audience: svc.Audience,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    """How many people would this reach? Sends nothing."""
    try:
        return svc.preview(session, who, audience)
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.post("", status_code=201)
def create(
    body: NewNotice,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
    idempotency_key: str | None = Header(default=None, max_length=80),
) -> dict:
    def work() -> dict:
        n = svc.create(
            session, who, title=body.title, body=body.body, audience=body.audience,
            priority=body.priority, requires_ack=body.requires_ack, title_or=body.title_or,
            body_or=body.body_or, publish_at=body.publish_at, expires_at=body.expires_at,
        )  # fmt: skip
        if body.send_now:
            svc.publish(session, who, n.id)
        return _brief(n)

    try:
        if idempotency_key:
            fp = idempotency.fingerprint("notice.create", body.model_dump(mode="json"))
            out, replayed = idempotency.run_once(session, who, idempotency_key, fp, work)
            return {**out, "replayed": replayed}
        return {**work(), "replayed": False}
    except idempotency.KeyReused:
        raise HTTPException(422, "idempotency key already used for a different notice") from None
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.get("")
def my_notices(
    unread: bool = False,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    return {"items": svc.my_notices(session, who, unread_only=unread)}


@router.get("/sent")
def sent(
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    if who.kind != "staff":
        raise HTTPException(403, "not allowed")
    return {"items": [_brief(n) for n in svc.my_sent(session, who)]}


@router.get("/{notice_id}")
def read(
    notice_id: int,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    out = svc.open_notice(session, who, notice_id)
    if out is None:
        raise HTTPException(404, "not found")
    return out


@router.post("/{notice_id}/acknowledge")
def acknowledge(
    notice_id: int,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        out = svc.acknowledge(session, who, notice_id)
    except eng.EngineError as exc:
        raise _http(exc) from None
    if out is None:
        raise HTTPException(404, "not found")
    return out


def _author_call(fn, session, who, notice_id, **kw):
    if who.kind != "staff":
        raise HTTPException(404, "not found")
    try:
        return fn(session, who, notice_id, **kw)
    except eng.NotAllowed:
        raise HTTPException(404, "not found") from None  # not yours looks like not existing
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.post("/{notice_id}/publish")
def publish(
    notice_id: int,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    return _brief(_author_call(svc.publish, session, who, notice_id))


@router.post("/{notice_id}/withdraw")
def withdraw(
    notice_id: int,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    return _brief(_author_call(svc.withdraw, session, who, notice_id))


@router.get("/{notice_id}/stats")
def stats(
    notice_id: int,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    return _author_call(svc.stats, session, who, notice_id)


@router.get("/{notice_id}/unread")
def unread(
    notice_id: int,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    return {"items": _author_call(svc.not_yet_read, session, who, notice_id)}


@router.post("/{notice_id}/remind")
def remind(
    notice_id: int,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    return {"reminded": _author_call(svc.remind, session, who, notice_id)}
