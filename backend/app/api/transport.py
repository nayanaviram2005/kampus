from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_session, settled_principal
from app.engine import requests as eng
from app.security.principal import Principal
from app.services import transport as svc

router = APIRouter(tags=["transport"])


def _http(exc: eng.EngineError) -> HTTPException:
    return HTTPException(403 if isinstance(exc, eng.NotAllowed) else 422, str(exc))


class RideIn(BaseModel):
    route_id: int
    stop: str | None = Field(default=None, max_length=80)


class RouteIn(BaseModel):
    id: int | None = None
    name: str = Field(max_length=80)
    stops: list[str] = Field(max_length=40)
    morning: str | None = Field(default=None, max_length=5)
    evening: str | None = Field(default=None, max_length=5)
    notes: str | None = Field(default=None, max_length=300)


class DelayIn(BaseModel):
    minutes: int = Field(ge=1, le=240)
    note: str = Field(default="", max_length=120)


class ResidenceIn(BaseModel):
    residence: str = Field(max_length=12)


@router.get("/api/transport")
def routes(
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    return svc.routes_view(session, who)


@router.post("/api/transport/ride")
def ride(
    body: RideIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return svc.ride(session, who, body.route_id, body.stop)
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.post("/api/transport/leave")
def leave(
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    svc.leave(session, who)
    return {"ok": True}


@router.post("/api/transport/routes", status_code=201)
def save_route(
    body: RouteIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        r = svc.save_route(
            session, who, route_id=body.id, name=body.name, stops=body.stops,
            morning=body.morning, evening=body.evening, notes=body.notes,
        )  # fmt: skip
    except eng.EngineError as exc:
        raise _http(exc) from None
    return svc._route_dict(r)


@router.post("/api/transport/routes/{route_id}/delay")
def delay(
    route_id: int,
    body: DelayIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return {"told": svc.announce_delay(session, who, route_id, body.minutes, body.note)}
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.post("/api/students/{registration_no}/residence")
def residence(
    registration_no: str,
    body: ResidenceIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return svc.set_residence(session, who, registration_no, body.residence)
    except eng.EngineError as exc:
        raise _http(exc) from None
