from collections.abc import Iterator

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.security.principal import Principal
from app.services import auth

bearer = HTTPBearer(auto_error=False)


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise


def client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def resolve_principal(creds: HTTPAuthorizationCredentials | None, session: Session) -> Principal:
    principal = auth.authenticate(session, creds.credentials) if creds else None
    if principal is None:
        raise HTTPException(401, "not signed in", headers={"WWW-Authenticate": "Bearer"})
    return principal


def current_principal(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: Session = Depends(get_session, scope="function"),
) -> Principal:
    cached = getattr(request.state, "principal", None)  # the policy check already resolved them
    return cached if cached is not None else resolve_principal(creds, session)


def settled_principal(principal: Principal = Depends(current_principal)) -> Principal:
    """Like current_principal, but refuses until a first-login password has been changed."""
    if principal.must_change_password:
        raise HTTPException(403, "password change required")
    return principal
