from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_session, settled_principal
from app.engine import requests as eng
from app.security.principal import Principal
from app.services import privacy as psvc
from app.services import safety as svc

router = APIRouter(tags=["safety"])


def _http(exc: eng.EngineError) -> HTTPException:
    if isinstance(exc, eng.NotAllowed):
        return HTTPException(404 if str(exc) == "not found" else 403, str(exc))
    return HTTPException(422, str(exc))


class SosIn(BaseModel):
    kind: str = Field(max_length=14)
    note: str | None = Field(default=None, max_length=300)
    place: str | None = Field(default=None, max_length=160)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)


class SosAct(BaseModel):
    action: str = Field(max_length=12)
    note: str | None = Field(default=None, max_length=500)


class RollIn(BaseModel):
    hostel_id: int
    absent: list[str] = Field(default_factory=list, max_length=200)


class VisitorIn(BaseModel):
    name: str = Field(max_length=120)
    relation: str | None = Field(default=None, max_length=40)
    phone: str | None = Field(default=None, max_length=15)
    purpose: str | None = Field(default=None, max_length=120)


class GateVisitor(BaseModel):
    action: str = Field(max_length=8)  # in | out | walkin
    visitor_id: int | None = None
    host_registration_no: str | None = Field(default=None, max_length=10)
    name: str | None = Field(default=None, max_length=120)
    id_last4: str | None = Field(default=None, max_length=4)
    relation: str | None = Field(default=None, max_length=40)
    phone: str | None = Field(default=None, max_length=15)
    purpose: str | None = Field(default=None, max_length=120)


class ConsentIn(BaseModel):
    purpose: str = Field(max_length=24)
    granted: bool


class DataReq(BaseModel):
    what: str = Field(max_length=10)
    note: str | None = Field(default=None, max_length=300)


@router.get("/api/help")
def help_(
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    return svc.help_contacts(session, who)


@router.post("/api/sos", status_code=201)
def sos(
    body: SosIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        a = svc.raise_sos(session, who, kind=body.kind, note=body.note, place=body.place,
                          lat=body.lat, lng=body.lng)  # fmt: skip
    except eng.EngineError as exc:
        raise _http(exc) from None
    return svc._sos_dict(session, a, False)


@router.get("/api/sos")
def sos_list(
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return {"items": svc.sos_list(session, who)}
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.post("/api/sos/{alert_id}/actions")
def sos_act(
    alert_id: int,
    body: SosAct,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return svc.sos_act(session, who, alert_id, body.action, body.note)
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.get("/api/rollcall/{hostel_id}")
def roll_sheet(
    hostel_id: int,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return svc.rollcall_sheet(session, who, hostel_id)
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.get("/api/rollcall")
def my_hostels(
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    ids = sorted(svc._hostels_of(who)) if who.kind == "staff" else []
    return {"hostels": [svc.rollcall_sheet(session, who, h)["hostel_id"] for h in ids]}


@router.post("/api/rollcall")
def take_roll(
    body: RollIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return svc.take_rollcall(session, who, body.hostel_id, body.absent)
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.get("/api/visitors")
def visitors(
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return {"items": svc.visitors_for(session, who)}
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.post("/api/visitors", status_code=201)
def pre_register(
    body: VisitorIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return svc.preregister(session, who, name=body.name, relation=body.relation,
                               phone=body.phone, purpose=body.purpose)  # fmt: skip
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.post("/api/visitors/gate")
def gate_visitor(
    body: GateVisitor,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return svc.visitor_gate(
            session, who, visitor_id=body.visitor_id, action=body.action,
            host_registration_no=body.host_registration_no, name=body.name,
            id_last4=body.id_last4, relation=body.relation, phone=body.phone, purpose=body.purpose,
        )  # fmt: skip
    except eng.EngineError as exc:
        raise _http(exc) from None


# ---------------------------------------------------------------- privacy


@router.get("/api/privacy")
def privacy(
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return {**psvc.privacy_view(session, who), "viewed": psvc.who_viewed(session, who)}
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.post("/api/privacy/consent")
def consent(
    body: ConsentIn,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return psvc.set_consent(session, who, body.purpose, body.granted)
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.get("/api/privacy/export")
def export(
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return psvc.export_my_data(session, who)
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.post("/api/privacy/request", status_code=201)
def data_request(
    body: DataReq,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return psvc.data_request(session, who, body.what, body.note)
    except eng.EngineError as exc:
        raise _http(exc) from None


@router.get("/api/access-log")
def access_log(
    registration_no: str | None = None,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        return {"items": psvc.access_report(session, who, registration_no)}
    except eng.EngineError as exc:
        raise _http(exc) from None
