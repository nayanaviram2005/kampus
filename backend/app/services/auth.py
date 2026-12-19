"""Login, sessions and password changes.

Rules: one generic failure message (no hint whether the ID exists), the same work done whether
or not it exists, a lockout after repeated failures, and opaque revocable session tokens whose
hash (not the token) is stored.
"""

import hashlib
import re
import secrets
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.ids.errors import InvalidIdError, clean
from app.models import AuthSession, Credential, Staff, Student
from app.security import totp
from app.security.passwords import DUMMY_HASH, MIN_LENGTH, hash_password, verify_password
from app.security.principal import Principal, RoleScope

_REGNO = re.compile(r"^[0-9]{10}$")
# Alumni (passed_out) may still sign in: they ask for character and no-dues certificates.
_BLOCKED_STUDENT = {"dropped", "suspended"}


class AuthError(Exception):
    """Deliberately vague: the caller learns only that it did not work."""


class WeakPasswordError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _find_credential(session: Session, identifier: str) -> Credential | None:
    try:
        ident = clean(identifier).upper()
    except InvalidIdError:
        return None
    if _REGNO.match(ident):
        stmt = (
            select(Credential)
            .join(Student, Student.id == Credential.student_id)
            .where(Student.registration_no == ident)
        )
    else:
        stmt = (
            select(Credential)
            .join(Staff, Staff.id == Credential.staff_id)
            .where(Staff.staff_code == ident)
        )
    return session.scalar(stmt)


def _our_college(registration_no: str) -> bool:
    """With a college lock set, only that college's students may use this installation."""
    return not settings.college_code or registration_no[4:7] == settings.college_code


def _account_active(session: Session, cred: Credential) -> bool:
    if cred.student_id is not None:
        student = session.get(Student, cred.student_id)
        return (
            student is not None
            and student.academic_status not in _BLOCKED_STUDENT
            and _our_college(student.registration_no)
        )
    staff = session.get(Staff, cred.staff_id)
    return staff is not None and staff.status != "resigned"


class CodeRequired(AuthError):  # noqa: N818
    """The password was right but this account needs its authenticator code too."""


# Staff roles that must use two-factor when REQUIRE_STAFF_2FA is on.
POWERFUL = (
    "admin", "super_admin", "tech_admin", "principal", "vice_principal",
    "accounts", "hr_officer", "exam_cell", "clerk", "grievance",
)  # fmt: skip


def login(
    session: Session, identifier: str, password: str, code: str | None = None
) -> tuple[str, Principal]:
    """Returns (token, principal) or raises AuthError. Caller commits the session."""
    cred = _find_credential(session, identifier)
    now = _now()
    stored = cred.password_hash if cred else DUMMY_HASH
    password_ok = verify_password(password, stored)  # always runs: constant work

    if cred is None:
        raise AuthError
    if cred.locked_until and cred.locked_until > now:
        raise AuthError
    if not password_ok or not _account_active(session, cred):
        cred.failed_attempts += 1
        if cred.failed_attempts >= settings.max_failed_logins:
            cred.locked_until = now + timedelta(minutes=settings.lockout_minutes)
            cred.failed_attempts = 0
        session.flush()
        raise AuthError

    if cred.totp_enabled and cred.staff_id is not None:
        if not code:
            raise CodeRequired
        step = totp.check(cred.totp_secret, code, cred.totp_last_step)
        if step is None and "-" in code:  # a one-time recovery code, used once
            h = totp.hash_recovery(code)
            left = list(cred.totp_recovery or [])
            if h in left:
                left.remove(h)
                cred.totp_recovery = left
                step = cred.totp_last_step or 0
        if step is None:
            cred.failed_attempts += 1
            if cred.failed_attempts >= settings.max_failed_logins:
                cred.locked_until = now + timedelta(minutes=settings.lockout_minutes)
                cred.failed_attempts = 0
            session.flush()
            raise AuthError
        cred.totp_last_step = step
    cred.failed_attempts, cred.locked_until, cred.last_login_at = 0, None, now
    token = secrets.token_urlsafe(32)
    session.add(
        AuthSession(
            token_hash=_token_hash(token),
            credential_id=cred.id,
            created_at=now,
            expires_at=now + timedelta(hours=settings.session_hours),
        )
    )
    session.flush()
    return token, _principal(session, cred)


def authenticate(session: Session, token: str) -> Principal | None:
    """Resolve a bearer token to a principal. Roles are re-read every time, so a role removed
    today stops working today."""
    row = session.execute(
        select(AuthSession, Credential)
        .join(Credential, Credential.id == AuthSession.credential_id)
        .where(AuthSession.token_hash == _token_hash(token))
    ).first()
    if row is None:
        return None
    auth, cred = row
    if auth.revoked_at is not None or auth.expires_at <= _now():
        return None
    if not _account_active(session, cred):
        return None
    return _principal(session, cred)


def logout(session: Session, token: str) -> None:
    auth = session.scalar(select(AuthSession).where(AuthSession.token_hash == _token_hash(token)))
    if auth and auth.revoked_at is None:
        auth.revoked_at = _now()


def set_password(session: Session, principal: Principal, new_password: str) -> None:
    """Change own password. Revokes every session, so a stolen token dies with the old password."""
    check_strength(new_password)
    cred = _credential_of(session, principal)
    cred.password_hash = hash_password(new_password)
    cred.must_change = False
    for auth in session.scalars(
        select(AuthSession).where(
            AuthSession.credential_id == cred.id, AuthSession.revoked_at.is_(None)
        )
    ):
        auth.revoked_at = _now()


def check_strength(password: str) -> None:
    if len(password) < MIN_LENGTH:
        raise WeakPasswordError(f"password must be at least {MIN_LENGTH} characters")
    if password.isdigit() or len(set(password)) < 4:
        raise WeakPasswordError("password is too easy to guess")


def create_credential(
    session: Session, *, student: Student | None = None, staff: Staff | None = None,
    password: str, must_change: bool = True,
) -> Credential:  # fmt: skip
    cred = Credential(
        student_id=student.id if student else None,
        staff_id=staff.id if staff else None,
        password_hash=hash_password(password),
        must_change=must_change,
    )
    session.add(cred)
    session.flush()
    return cred


def activate_student(
    session: Session, registration_no: str, date_of_birth: date, mobile_last4: str, password: str
) -> None:
    """First-time sign-up for a student the college has loaded. Three things only the student (and
    the college record) knows must match. Every failure raises the same AuthError, so the answer
    never reveals which part was wrong or whether the number exists. The caller rate limits."""
    try:
        reg = clean(registration_no).upper()
    except InvalidIdError:
        raise AuthError from None
    student = session.scalar(select(Student).where(Student.registration_no == reg))
    ok = (
        student is not None
        and student.academic_status not in _BLOCKED_STUDENT
        and _our_college(student.registration_no)
        and student.date_of_birth == date_of_birth
        and mobile_last4.isdigit()
        and student.mobile[-4:] == mobile_last4
        and session.scalar(select(Credential.id).where(Credential.student_id == student.id)) is None
    )
    if not ok:
        raise AuthError
    check_strength(password)
    create_credential(session, student=student, password=password, must_change=False)


def _credential_of(session: Session, principal: Principal) -> Credential:
    column = Credential.student_id if principal.kind == "student" else Credential.staff_id
    return session.scalars(select(Credential).where(column == principal.id)).one()


def _principal(session: Session, cred: Credential) -> Principal:
    if cred.student_id is not None:
        student = session.get(Student, cred.student_id)
        return Principal("student", student.id, student.registration_no, cred.must_change)
    return _principal_for_staff(session, cred.staff_id, cred.must_change)


def _principal_for_staff(session: Session, staff_id: int, must_change: bool = False) -> Principal:
    """Build a staff principal from the database, e.g. for a worker acting for an author."""
    staff = session.scalar(
        select(Staff)
        .where(Staff.id == staff_id)
        .options(selectinload(Staff.roles))
        .execution_options(populate_existing=True)  # roles are always re-read, never cached
    )
    scopes = tuple(
        RoleScope(r.role, r.hostel_id, r.department_id, r.gate_id, r.mess_id) for r in staff.roles
    )
    from app.services import delegation  # noqa: PLC0415

    lent = tuple(delegation.active_scopes(session, staff.id))
    enroll = False
    if settings.require_staff_2fa and any(r.role in POWERFUL for r in staff.roles):
        enabled = session.scalar(
            select(Credential.totp_enabled).where(Credential.staff_id == staff.id)
        )
        enroll = not enabled
    return Principal("staff", staff.id, staff.staff_code, must_change, enroll, scopes + lent)
