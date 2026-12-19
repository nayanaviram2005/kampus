import asyncio
import logging
import time

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api import academics as academics_api
from app.api import auth as auth_api
from app.api import campuslife as campuslife_api
from app.api import certificates as certificates_api
from app.api import clubs as clubs_api
from app.api import complaints as complaints_api
from app.api import fees as fees_api
from app.api import forum as forum_api
from app.api import gatepass as gatepass_api
from app.api import home as home_api
from app.api import learning as learning_api
from app.api import leave as leave_api
from app.api import notices as notices_api
from app.api import notifications as notifications_api
from app.api import ops as ops_api
from app.api import people as people_api
from app.api import rbac as rbac_api
from app.api import safety as safety_api
from app.api import sections as sections_api
from app.api import transport as transport_api
from app.config import settings
from app.db import engine
from app.security.access import enforce as enforce_policy

log = logging.getLogger("campus")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

# The docs pages are for development only; in production the API describes nothing about itself.
_dev = settings.app_env == "dev"
app = FastAPI(
    dependencies=[Depends(enforce_policy)],
    title="KAMPUS API",
    version="0.1.0",
    docs_url="/api/docs" if _dev else None,
    redoc_url=None,
    openapi_url="/api/openapi.json" if _dev else None,
)

_origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
if _origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_origins,  # an explicit list, never "*" (requests carry a bearer token)
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
        max_age=600,
    )

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "camera=(self), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}


@app.middleware("http")
async def harden(request: Request, call_next):
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:  # noqa: BLE001 - last line of defence: log it, answer without details
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        response = JSONResponse({"detail": "something went wrong"}, status_code=500)
    for k, v in SECURITY_HEADERS.items():
        response.headers.setdefault(k, v)
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    ms = (time.perf_counter() - started) * 1000
    if response.status_code >= 500 or ms > 1500:
        log.warning("%s %s -> %s in %.0f ms", request.method, request.url.path,
                    response.status_code, ms)  # fmt: skip
    return response


class ConcurrencyLimit:
    """Let at most N requests run at once; the rest wait their turn (briefly) outside the thread
    and connection pools. Without it a burst can leave every thread waiting for a database
    connection while the connections wait for a thread to finish them: a deadlock. Pure ASGI, so
    the slot is held until the request's dependencies (and the commit) have finished."""

    def __init__(self, inner, limit: int, wait_seconds: float = 15.0):
        self.inner, self.wait = inner, wait_seconds
        self.slots = asyncio.Semaphore(limit)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.inner(scope, receive, send)
        try:
            await asyncio.wait_for(self.slots.acquire(), self.wait)
        except TimeoutError:
            log.warning("server busy: %s %s turned away", scope["method"], scope["path"])
            body = b'{"detail":"the server is busy, please try again"}'
            await send({"type": "http.response.start", "status": 503, "headers": [
                (b"content-type", b"application/json"), (b"retry-after", b"5"),
                (b"content-length", str(len(body)).encode())]})  # fmt: skip
            return await send({"type": "http.response.body", "body": body})
        try:
            await self.inner(scope, receive, send)
        finally:
            self.slots.release()


# Added last, so it is the outermost layer and covers everything else.
app.add_middleware(ConcurrencyLimit, limit=settings.max_concurrent_requests)

app.include_router(auth_api.router)
app.include_router(people_api.router)
app.include_router(notifications_api.router)
app.include_router(complaints_api.router)
app.include_router(gatepass_api.router)
app.include_router(certificates_api.router)
app.include_router(notices_api.router)
app.include_router(home_api.router)
app.include_router(fees_api.router)
app.include_router(transport_api.router)
app.include_router(forum_api.router)
app.include_router(rbac_api.router)
app.include_router(safety_api.router)
app.include_router(academics_api.router)
app.include_router(clubs_api.router)
app.include_router(learning_api.router)
app.include_router(leave_api.router)
app.include_router(campuslife_api.router)
app.include_router(sections_api.router)
app.include_router(ops_api.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    """Liveness check used by the reverse proxy and by tests. Does not touch the database."""
    return {"status": "ok", "env": settings.app_env}


@app.get("/api/health/db")
def health_db() -> dict[str, str]:
    """Readiness check: confirms the database accepts connections."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except SQLAlchemyError:
        # Do not leak connection details to the caller.
        raise HTTPException(status_code=503, detail="database unavailable") from None
    return {"status": "ok"}
