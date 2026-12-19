from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import bearer, client_key, current_principal, get_session
from app.config import settings
from app.security import totp
from app.security.principal import Principal
from app.security.ratelimit import RateLimiter
from app.services import auth

router = APIRouter(prefix="/api/auth", tags=["auth"])
limiter = RateLimiter(settings.login_requests_per_minute)
# Guessing a date of birth is the risk here, so: few tries per address, and very few per student.
activate_limiter = RateLimiter(5)
activate_by_student = RateLimiter(5, window_seconds=3600)


class LoginIn(BaseModel):
    identifier: str = Field(max_length=40)
    password: str = Field(max_length=200)
    code: str | None = Field(default=None, max_length=10)


class ActivateIn(BaseModel):
    registration_no: str = Field(max_length=20)
    date_of_birth: date
    mobile_last4: str = Field(min_length=4, max_length=4)
    password: str = Field(max_length=200)


class PasswordIn(BaseModel):
    new_password: str = Field(max_length=200)


@router.post("/login")
def login(
    body: LoginIn, request: Request, session: Session = Depends(get_session, scope="function")
) -> dict:
    if not limiter.allow(client_key(request)):
        raise HTTPException(429, "too many attempts, wait a minute", headers={"Retry-After": "60"})
    try:
        token, principal = auth.login(session, body.identifier, body.password, body.code)
    except auth.CodeRequired:
        raise HTTPException(
            401, "two-factor code required", headers={"X-Two-Factor": "required"}
        ) from None
    except auth.AuthError:
        session.commit()  # keep the failed-attempt counter even though we answer with an error
        raise HTTPException(401, "wrong ID or password") from None
    return {
        "token": token,
        "kind": principal.kind,
        "key": principal.key,
        "roles": sorted(principal.roles),
        "must_change_password": principal.must_change_password,
        "must_enroll_2fa": principal.must_enroll_2fa,
    }


@router.post("/activate", status_code=201)
def activate(
    body: ActivateIn, request: Request, session: Session = Depends(get_session, scope="function")
) -> dict:
    """A student sets a first password. Staff are given theirs by the college instead."""
    key = "".join(ch for ch in body.registration_no if ch.isalnum())[:20]
    if not activate_limiter.allow(client_key(request)) or not activate_by_student.allow(key):
        raise HTTPException(
            429, "too many attempts, try again later", headers={"Retry-After": "600"}
        )
    try:
        auth.activate_student(
            session, body.registration_no, body.date_of_birth, body.mobile_last4, body.password
        )
    except auth.WeakPasswordError as exc:
        raise HTTPException(422, str(exc)) from None
    except auth.AuthError:
        raise HTTPException(
            403, "these details do not match, or the account is already active; ask the office"
        ) from None
    return {"status": "account ready, please sign in"}


@router.get("/me")
def me(principal: Principal = Depends(current_principal)) -> dict:
    return {
        "kind": principal.kind,
        "key": principal.key,
        "roles": sorted(principal.roles),
        "must_change_password": principal.must_change_password,
    }


@router.post("/password")
def change_password(
    body: PasswordIn,
    principal: Principal = Depends(current_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    try:
        auth.set_password(session, principal, body.new_password)
    except auth.WeakPasswordError as exc:
        raise HTTPException(422, str(exc)) from None
    return {"status": "changed, please sign in again"}


@router.post("/logout")
def logout(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    if creds:
        auth.logout(session, creds.credentials)
    return {"status": "signed out"}


class CodeIn(BaseModel):
    code: str = Field(max_length=10)
    password: str | None = Field(default=None, max_length=200)


def _staff_cred(session: Session, principal: Principal):
    from app.models import Credential

    if principal.kind != "staff":
        raise HTTPException(403, "staff only")
    return session.scalars(select(Credential).where(Credential.staff_id == principal.id)).one()


@router.get("/me/2fa")
def two_factor_status(
    principal: Principal = Depends(current_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    cred = _staff_cred(session, principal)
    return {"enabled": bool(cred.totp_enabled), "required": principal.must_enroll_2fa}


@router.post("/me/2fa/start")
def two_factor_start(
    principal: Principal = Depends(current_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    """Make a new secret to put in an authenticator app. It does nothing until confirmed."""
    cred = _staff_cred(session, principal)
    if cred.totp_enabled:
        raise HTTPException(422, "already on; turn it off first")
    cred.totp_secret = totp.new_secret()
    return {"secret": cred.totp_secret, "uri": totp.uri(cred.totp_secret, principal.key)}


@router.post("/me/2fa/confirm")
def two_factor_confirm(
    body: CodeIn,
    principal: Principal = Depends(current_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    cred = _staff_cred(session, principal)
    if not cred.totp_secret or cred.totp_enabled:
        raise HTTPException(422, "start setup first")
    step = totp.check(cred.totp_secret, body.code)
    if step is None:
        raise HTTPException(422, "that code is not right; check the phone clock")
    cred.totp_enabled, cred.totp_last_step = True, step
    codes = totp.new_recovery_codes()
    cred.totp_recovery = [totp.hash_recovery(c) for c in codes]
    return {"enabled": True, "recovery_codes": codes}  # shown once; only hashes are kept


@router.post("/me/2fa/recovery")
def two_factor_new_recovery(
    body: CodeIn,
    principal: Principal = Depends(current_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    """A fresh set of recovery codes (the old ones stop working). Needs a current code."""
    cred = _staff_cred(session, principal)
    if not cred.totp_enabled:
        raise HTTPException(422, "it is not on")
    step = totp.check(cred.totp_secret, body.code, cred.totp_last_step)
    if step is None:
        raise HTTPException(422, "that code is not right")
    cred.totp_last_step = step
    codes = totp.new_recovery_codes()
    cred.totp_recovery = [totp.hash_recovery(c) for c in codes]
    return {"recovery_codes": codes}


@router.post("/admin/staff/{code}/2fa-reset")
def two_factor_admin_reset(
    code: str,
    principal: Principal = Depends(current_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    """An admin clears a colleague's two-factor after a lost phone. Never one's own."""
    from app.engine import audit
    from app.models import Credential, Staff

    if principal.kind != "staff" or not principal.has_role("admin", "super_admin"):
        raise HTTPException(403, "not allowed")
    staff = session.scalar(select(Staff).where(Staff.staff_code == code.strip()))
    if staff is None:
        raise HTTPException(404, "not found")
    if staff.id == principal.id:
        raise HTTPException(403, "ask another admin to reset yours")
    cred = session.scalar(select(Credential).where(Credential.staff_id == staff.id))
    cred.totp_enabled, cred.totp_secret = False, None
    cred.totp_last_step, cred.totp_recovery = None, None
    audit.record(
        session, actor_kind="staff", actor_key=principal.key, action="two_factor.reset",
        object_type="staff", object_id=staff.staff_code, detail={},
    )
    return {"reset": True}


@router.post("/me/2fa/off")
def two_factor_off(
    body: CodeIn,
    principal: Principal = Depends(current_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    """Turning it off needs a current code. Staff who must use it cannot turn it off."""
    cred = _staff_cred(session, principal)
    if not cred.totp_enabled:
        raise HTTPException(422, "it is not on")
    if any(r in auth.POWERFUL for r in principal.roles) and settings.require_staff_2fa:
        raise HTTPException(403, "your role must keep two-factor on")
    if totp.check(cred.totp_secret, body.code, cred.totp_last_step) is None:
        raise HTTPException(422, "that code is not right")
    cred.totp_enabled, cred.totp_secret, cred.totp_last_step = False, None, None
    return {"enabled": False}
