from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_session, settled_principal
from app.engine import idempotency
from app.engine import requests as eng
from app.models import Request
from app.security.principal import Principal
from app.services import forum as svc
from app.services import grievances as gsvc
from app.workflows import grievance as gwf

router = APIRouter(tags=["forum"])


def _http(exc: eng.EngineError) -> HTTPException:
    if isinstance(exc, eng.NotAllowed):
        return HTTPException(404 if str(exc) == "not found" else 403, str(exc))
    return HTTPException(
        409 if isinstance(exc, (eng.BadTransition, eng.Conflict)) else 422, str(exc)
    )


class PostIn(BaseModel):
    title: str = Field(max_length=140)
    body: str = Field(max_length=2000)
    category: str = Field(default="general", max_length=20)
    scope: str = Field(max_length=8)
    anonymous: bool = False


class CommentIn(BaseModel):
    body: str = Field(max_length=1000)
    anonymous: bool = False


class TextIn(BaseModel):
    text: str = Field(max_length=2000)


class ReportIn(BaseModel):
    reason: str = Field(max_length=200)
    comment_id: int | None = None


class ModerateIn(BaseModel):
    action: str = Field(max_length=14)
    reason: str = Field(default="", max_length=200)
    into: int | None = None
    comment_id: int | None = None


class ResolveIn(BaseModel):
    resolved: bool = True


@router.get("/api/forum")
def posts(
    sort: str = "top", status: str | None = None, scope: str | None = None,
    limit: int = 40, offset: int = 0,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:  # fmt: skip
    items = svc.listing(session, who, sort=sort, status=status, scope=scope,
                        limit=max(1, min(limit, 100)), offset=max(offset, 0))  # fmt: skip
    return {"items": items, "categories": list(svc.CATEGORIES)}


@router.get("/api/forum/similar")
def similar(
    title: str,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    if who.kind != "student":
        return {"items": []}
    return {"items": svc.similar(session, who, title[:140])}


@router.get("/api/forum/reports")
def reports(
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return {"items": svc.reports(session, who)}
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.post("/api/forum", status_code=201)
def new_post(
    body: PostIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
    idempotency_key: str | None = Header(default=None, max_length=80),
) -> dict:
    def work() -> dict:
        p = svc.create_post(
            session, who, title=body.title, body=body.body, category=body.category,
            scope=body.scope, anonymous=body.anonymous,
        )  # fmt: skip
        return svc.listing_one(session, who, p)

    try:
        if idempotency_key:
            fp = idempotency.fingerprint("forum.post", body.model_dump())
            out, _ = idempotency.run_once(session, who, idempotency_key, fp, work)
            return out
        return work()
    except idempotency.KeyReused:
        raise HTTPException(422, "idempotency key already used for a different request") from None
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.get("/api/forum/{post_id}")
def post_detail(
    post_id: int,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return svc.detail(session, who, post_id)
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.post("/api/forum/{post_id}/vote")
def vote(
    post_id: int,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return svc.toggle_vote(session, who, post_id)
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.post("/api/forum/{post_id}/comments", status_code=201)
def add_comment(
    post_id: int,
    body: CommentIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        c = svc.comment(session, who, post_id, body.body, body.anonymous)
    except eng.EngineError as exc:
        raise _http(exc) from None
    return {"id": c.id}


@router.post("/api/forum/{post_id}/reply")
def official_reply(
    post_id: int,
    body: TextIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        p = svc.reply(session, who, post_id, body.text)
    except eng.EngineError as exc:
        raise _http(exc) from None
    return {"status": p.status}


@router.post("/api/forum/{post_id}/resolve")
def resolve(
    post_id: int,
    body: ResolveIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return {"status": svc.set_resolved(session, who, post_id, body.resolved).status}
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.post("/api/forum/{post_id}/report")
def report(
    post_id: int,
    body: ReportIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        svc.report(session, who, post_id, body.reason, body.comment_id)
    except eng.EngineError as exc:
        raise _http(exc) from None
    return {"ok": True}


@router.post("/api/forum/{post_id}/moderate")
def moderate(
    post_id: int,
    body: ModerateIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return svc.moderate(session, who, post_id, body.action, reason=body.reason,
                            into=body.into, comment_id=body.comment_id)  # fmt: skip
    except eng.EngineError as exc:
        raise _http(exc) from None


# ---------------------------------------------------------------- private reports


class GrievanceIn(BaseModel):
    type: str = Field(max_length=20)
    text: str = Field(max_length=3000)
    anonymous: bool = False
    about: str | None = Field(default=None, max_length=120)


class GAction(BaseModel):
    action: str = Field(max_length=20)
    note: str | None = Field(default=None, max_length=1000)
    expected_version: int | None = None


def _gload(session: Session, who: Principal, ref: str) -> Request:
    req = session.scalar(select(Request).where(Request.reference == ref.upper()))
    if req is None or req.kind != gwf.KIND or not gsvc.can_view(who, req):
        raise HTTPException(404, "not found")
    return req


@router.post("/api/grievances", status_code=201)
def file_grievance(
    body: GrievanceIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        req = gsvc.create(session, who, gtype=body.type, text_=body.text,
                          anonymous=body.anonymous, about=body.about)  # fmt: skip
    except eng.EngineError as exc:
        raise _http(exc) from None
    return {"reference": req.reference, "status": req.status}


@router.get("/api/grievances")
def my_grievances(
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    rows = gsvc.list_for(session, who)
    return {"items": [{"reference": r.reference, "type": r.payload["type"],
                       "title": gwf.TYPES[r.payload["type"]], "status": r.status,
                       "created_at": r.created_at.isoformat()} for r in rows]}  # fmt: skip


@router.get("/api/grievances/{reference}")
def grievance(
    reference: str,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    req = _gload(session, who, reference)
    return {**gsvc.summary(session, who, req), "actions": eng.available_actions(session, who, req)}


@router.post("/api/grievances/{reference}/actions")
def grievance_action(
    reference: str,
    body: GAction,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    req = _gload(session, who, reference)
    try:
        req = eng.transition(session, req.id, body.action, who, note=body.note,
                             expected_version=body.expected_version)  # fmt: skip
    except eng.EngineError as exc:
        raise _http(exc) from None
    return {"reference": req.reference, "status": req.status}
