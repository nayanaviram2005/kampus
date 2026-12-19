from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_session, settled_principal
from app.engine import audit
from app.models import Department, Gate, Hostel, Mess, Staff, StaffRole
from app.models.people import ROLES
from app.security import rbac
from app.security.principal import Principal

router = APIRouter(tags=["rbac"])


class GrantIn(BaseModel):
    role: str = Field(max_length=14)
    hostel_id: int | None = None
    department_id: int | None = None
    gate_id: int | None = None
    mess_id: int | None = None
    trade: str | None = Field(default=None, max_length=20)


def _roles_of(s: Staff) -> list[dict]:
    return [
        {"id": r.id, "role": r.role, "hostel_id": r.hostel_id, "department_id": r.department_id,
         "gate_id": r.gate_id, "mess_id": r.mess_id, "trade": r.trade}
        for r in s.roles
    ]  # fmt: skip


@router.get("/api/me/permissions")
def my_permissions(
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    from app.services import clubs  # noqa: PLC0415

    return {
        "roles": sorted(who.roles),
        "permissions": rbac.permissions_of(who),
        "clubs_led": sorted(clubs.led_clubs(session, who)),  # object-level: set by the admin
    }


@router.get("/api/admin/rbac")
def matrix(
    who: Principal = Depends(rbac.require("admin.roles")),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    return {
        "matrix": {p: list(r) for p, r in rbac.PERMISSIONS.items()},
        "roles": list(ROLES),
        "grantable": [r for r in ROLES if rbac.may_grant(who, r)],
        "scope_field": rbac.SCOPE_FIELD,
        "scopes": {
            "hostel_id": [{"id": h.id, "name": h.name} for h in session.scalars(select(Hostel))],
            "department_id": [
                {"id": d.id, "name": d.name} for d in session.scalars(select(Department))
            ],
            "gate_id": [{"id": g.id, "name": g.name} for g in session.scalars(select(Gate))],
            "mess_id": [{"id": m.id, "name": m.name} for m in session.scalars(select(Mess))],
        },
    }  # fmt: skip


@router.get("/api/admin/staff")
def find_staff(
    q: str = "",
    who: Principal = Depends(rbac.require("admin.roles")),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    q = q.strip()
    stmt = select(Staff).order_by(Staff.staff_code).limit(30)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Staff.staff_code.ilike(like), Staff.full_name.ilike(like)))
    return {"items": [{"staff_code": s.staff_code, "name": s.full_name,
                       "designation": s.designation, "roles": _roles_of(s)}
                      for s in session.scalars(stmt)]}  # fmt: skip


def _target(session: Session, code: str) -> Staff:
    s = session.scalar(select(Staff).where(Staff.staff_code == code.upper()))
    if s is None:
        raise HTTPException(404, "no such staff member")
    return s


@router.post("/api/admin/staff/{code}/roles", status_code=201)
def grant(
    code: str,
    body: GrantIn,
    who: Principal = Depends(rbac.require("admin.roles")),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    s = _target(session, code)
    if s.id == who.id:
        raise HTTPException(403, "nobody changes their own roles")
    if body.role not in ROLES or not rbac.may_grant(who, body.role):
        raise HTTPException(403, "you cannot hand out this role")
    need = rbac.SCOPE_FIELD.get(body.role)
    given = {
        k: getattr(body, k) for k in ("hostel_id", "department_id", "gate_id", "mess_id", "trade")
    }
    if need and given[need] is None:
        raise HTTPException(422, f"a {body.role} needs {need.replace('_id', '')}")
    if any(v is not None for k, v in given.items() if k != need):
        raise HTTPException(422, "that scope does not apply to this role")
    dup = session.scalar(select(StaffRole.id).where(
        StaffRole.staff_id == s.id, StaffRole.role == body.role,
        *[getattr(StaffRole, k).is_(None) if v is None else getattr(StaffRole, k) == v
          for k, v in given.items()]))  # fmt: skip
    if dup:
        raise HTTPException(409, "they already hold this role")
    r = StaffRole(staff_id=s.id, role=body.role, **given)
    session.add(r)
    session.flush()
    scope = {k: v for k, v in given.items() if v is not None}
    audit.record(
        session, actor_kind="staff", actor_key=who.key, action="rbac.grant",
        object_type="staff", object_id=s.staff_code, detail={"role": body.role, **scope},
    )  # fmt: skip
    return {"id": r.id}


@router.post("/api/admin/staff/{code}/roles/{role_id}/revoke")
def revoke(
    code: str,
    role_id: int,
    who: Principal = Depends(rbac.require("admin.roles")),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    s = _target(session, code)
    if s.id == who.id:
        raise HTTPException(403, "nobody changes their own roles")
    r = session.get(StaffRole, role_id)
    if r is None or r.staff_id != s.id:
        raise HTTPException(404, "not found")
    if not rbac.may_grant(who, r.role):
        raise HTTPException(403, "you cannot take away this role")
    if r.role == "super_admin":
        left = session.scalar(
            select(func.count()).select_from(StaffRole).where(StaffRole.role == "super_admin")
        )
        if (left or 0) <= 1:
            raise HTTPException(409, "the last super admin cannot be removed")
    session.delete(r)
    audit.record(session, actor_kind="staff", actor_key=who.key, action="rbac.revoke",
                 object_type="staff", object_id=s.staff_code, detail={"role": r.role})  # fmt: skip
    session.flush()
    return {"ok": True}
