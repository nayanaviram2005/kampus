from fastapi import APIRouter, Depends, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_session, settled_principal
from app.engine import idempotency
from app.engine import requests as eng
from app.models import Request, Staff
from app.security.principal import Principal
from app.services import complaints as svc
from app.services import photos, proxy
from app.workflows import complaint as wf

router = APIRouter(prefix="/api/complaints", tags=["complaints"])


class NewComplaint(BaseModel):
    category: str = Field(max_length=20)
    description: str = Field(max_length=2000)
    location: str | None = Field(default=None, max_length=120)
    asset_tag: str | None = Field(default=None, max_length=40)
    on_behalf_of: str | None = Field(default=None, max_length=10)  # registration no.


class Action(BaseModel):
    action: str = Field(max_length=20)
    note: str | None = Field(default=None, max_length=1000)
    technician: str | None = Field(default=None, max_length=20)  # staff code, for assign
    expected_version: int | None = None


def _summary(req: Request) -> dict:
    return {
        "reference": req.reference,
        "category": req.payload["category"],
        "place": req.payload["place"],
        "status": req.status,
        "priority": req.priority,
        "created_at": req.created_at,
        "due_at": req.sla_due_at,
        "escalation_level": req.escalation_level,
        "version": req.version,
    }


def _load(session: Session, who: Principal, reference: str) -> Request:
    req = session.scalar(select(Request).where(Request.reference == reference.upper()))
    # Not allowed to see it looks exactly like it not existing.
    if req is None or req.kind != wf.KIND or not svc.can_view(session, who, req):
        raise HTTPException(404, "not found")
    return req


def _http(exc: eng.EngineError) -> HTTPException:
    code = {eng.NotAllowed: 403, eng.BadTransition: 409, eng.Conflict: 409}.get(type(exc), 422)
    return HTTPException(code, str(exc))


@router.post("", status_code=201)
def file_complaint(
    body: NewComplaint,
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
        req, duplicate = svc.file_complaint(
            session, student, category=body.category, description=body.description,
            location=body.location, asset_tag=body.asset_tag, filed_by=filed_by,
        )  # fmt: skip
        return {**_summary_json(req), "already_reported": duplicate}

    try:
        if idempotency_key:
            fp = idempotency.fingerprint("complaint.create", body.model_dump())
            out, replayed = idempotency.run_once(session, who, idempotency_key, fp, work)
            return {**out, "replayed": replayed}
        return {**work(), "replayed": False}
    except idempotency.KeyReused:
        raise HTTPException(422, "idempotency key already used for a different request") from None
    except eng.EngineError as exc:
        raise _http(exc) from None


def _summary_json(req: Request) -> dict:
    s = _summary(req)
    return {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in s.items()}


@router.get("")
def my_complaints(
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    limit = max(1, min(limit, 100))
    rows = svc.list_for(session, who, status=status, limit=limit, offset=max(offset, 0))
    return {"items": [_summary(r) for r in rows]}


@router.get("/{reference}")
def detail(
    reference: str,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    req = _load(session, who, reference)
    return {
        **_summary(req),
        "description": req.payload["description"],
        "asset_tag": req.payload.get("asset_tag"),
        "also_reported": len(req.payload.get("also_reported_by", [])),
        "photos": req.payload.get("photos", []),
        "actions": eng.available_actions(session, who, req),
        "timeline": [
            {"at": e.at, "action": e.action, "to": e.to_status, "by": e.actor_key, "note": e.note}
            for e in svc.timeline(session, req)
        ],
    }


@router.post("/{reference}/photos", status_code=201)
async def add_photo(
    reference: str,
    file: UploadFile,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    req = _load(session, who, reference)
    if req.closed_at is not None:
        raise HTTPException(409, "this complaint is closed")
    mine = who.kind == "student" and who.id == req.requester_student_id
    if not mine and not who.has_role("warden", "admin", "super_admin"):
        raise HTTPException(403, "not allowed")
    current = req.payload.get("photos", [])
    if len(current) >= photos.MAX_PHOTOS:
        raise HTTPException(422, f"at most {photos.MAX_PHOTOS} photos")
    data = await file.read(photos.MAX_BYTES + 1)
    try:
        photo_id = photos.save(data)
    except photos.PhotoError as exc:
        raise HTTPException(422, str(exc)) from None
    req.payload = {**req.payload, "photos": [*current, photo_id]}
    req.version += 1
    session.flush()
    return {"photos": req.payload["photos"]}


@router.get("/{reference}/photos/{photo_id}")
def get_photo(
    reference: str,
    photo_id: str,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> FileResponse:
    req = _load(session, who, reference)
    path = photos.path_of(photo_id)
    if path is None or photo_id not in req.payload.get("photos", []):
        raise HTTPException(404, "not found")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private"})


@router.post("/{reference}/actions")
def act(
    reference: str,
    body: Action,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    req = _load(session, who, reference)
    try:
        if body.action in ("assign", "reassign"):
            if not body.technician:
                raise HTTPException(422, "choose a technician")
            req = svc.assign(session, who, req, body.technician, note=body.note,
                             expected_version=body.expected_version)  # fmt: skip
        else:
            req = eng.transition(session, req.id, body.action, who, note=body.note,
                                 expected_version=body.expected_version)  # fmt: skip
    except eng.EngineError as exc:
        raise _http(exc) from None
    return _summary(req)


@router.get("/staff/technicians/{category}")
def technicians(
    category: str,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    """Who can be assigned: for the assign dropdown. Managers only."""
    if not who.has_role("warden", "admin", "super_admin"):
        raise HTTPException(403, "not allowed")
    from app.models import StaffRole

    trade = wf.CATEGORIES.get(category)
    stmt = (
        select(Staff.staff_code, Staff.full_name)
        .join(StaffRole)
        .where(StaffRole.role == "technician", Staff.status == "active")
    )
    if trade:
        stmt = stmt.where(StaffRole.trade == trade)
    return {"items": [{"staff_code": c, "name": n} for c, n in session.execute(stmt.distinct())]}
