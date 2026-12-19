# ruff: noqa: E501
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_session, settled_principal
from app.engine import requests as eng
from app.models import Request
from app.security.principal import Principal
from app.services import leave as svc
from app.workflows import leave as wf

router = APIRouter(tags=["leave"])
_WHO, _DB = Depends(settled_principal), Depends(get_session, scope="function")


class LeaveIn(BaseModel):
    type: str = Field(max_length=10)
    from_day: date
    to_day: date
    reason: str = Field(max_length=300)
    medical_note: str | None = Field(default=None, max_length=200)


class ActionIn(BaseModel):
    action: str = Field(max_length=16)
    note: str | None = Field(default=None, max_length=500)
    expected_version: int | None = None


def _http(exc: eng.EngineError) -> HTTPException:
    code = {eng.NotAllowed: 403, eng.BadTransition: 409, eng.Conflict: 409}.get(type(exc), 422)
    return HTTPException(code, str(exc))


def _load(session: Session, who: Principal, reference: str) -> Request:
    req = session.scalar(select(Request).where(Request.reference == reference.upper()))
    if req is None or req.kind != wf.KIND or not svc.can_view(session, who, req):
        raise HTTPException(404, "not found")
    return req


@router.post("/api/leave", status_code=201)
def apply(body: LeaveIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    try:
        req = svc.apply(
            session,
            who,
            ltype=body.type,
            from_day=body.from_day,
            to_day=body.to_day,
            reason=body.reason,
            medical_note=body.medical_note,
        )
    except eng.EngineError as exc:
        raise _http(exc) from None
    return svc.summary(session, req)


@router.get("/api/leave")
def mine(status: str | None = None, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {
        "items": [
            {**svc.summary(session, r), "actions": eng.available_actions(session, who, r)}
            for r in svc.list_for(session, who, status)
        ]
    }


@router.get("/api/leave/{reference}")
def detail(reference: str, who: Principal = _WHO, session: Session = _DB) -> dict:
    req = _load(session, who, reference)
    return {**svc.summary(session, req), "actions": eng.available_actions(session, who, req)}


@router.post("/api/leave/{reference}/actions")
def act(reference: str, body: ActionIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    req = _load(session, who, reference)
    try:
        req = eng.transition(
            session,
            req.id,
            body.action,
            who,
            note=body.note,
            expected_version=body.expected_version,
        )
    except eng.EngineError as exc:
        raise _http(exc) from None
    return svc.summary(session, req)
