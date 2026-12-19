"""Hash-chained audit log.

hash(row) = SHA-256(previous hash + the row's own fields, in a fixed canonical form).
Appends are serialised with a Postgres advisory lock held until the transaction ends, so two
concurrent requests can never both extend the same "last" row and fork the chain.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import AuditLog

GENESIS = "0" * 64
_LOCK_KEY = 7_042_026  # arbitrary, fixed: "the audit chain"


def _canonical(
    at: datetime, actor_kind: str, actor_key: str, action: str, object_type: str,
    object_id: str, detail: dict,
) -> str:  # fmt: skip
    return json.dumps(
        [at.astimezone(UTC).isoformat(), actor_kind, actor_key, action, object_type, object_id,
         detail],
        sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str,
    )  # fmt: skip


def _digest(prev_hash: str, canonical: str) -> str:
    return hashlib.sha256((prev_hash + canonical).encode()).hexdigest()


def record(
    session: Session, *, actor_kind: str, actor_key: str, action: str, object_type: str,
    object_id: object, detail: dict | None = None, at: datetime | None = None,
) -> AuditLog:  # fmt: skip
    """Append one entry. Part of the caller's transaction: it commits or rolls back with it."""
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK_KEY})
    prev = session.scalar(select(AuditLog.hash).order_by(AuditLog.id.desc()).limit(1)) or GENESIS
    at = at or datetime.now(UTC)
    detail = detail or {}
    row = AuditLog(
        at=at, actor_kind=actor_kind, actor_key=actor_key, action=action,
        object_type=object_type, object_id=str(object_id), detail=detail, prev_hash=prev,
        hash=_digest(
            prev, _canonical(at, actor_kind, actor_key, action, object_type, str(object_id), detail)
        ),
    )  # fmt: skip
    session.add(row)
    session.flush()
    return row


@dataclass(frozen=True)
class ChainReport:
    ok: bool
    checked: int
    first_bad_id: int | None = None
    reason: str | None = None


def verify_chain(session: Session, *, batch: int = 5000) -> ChainReport:
    """Recompute every hash from the start. Reports the first row that does not match."""
    prev, checked, last_id = GENESIS, 0, 0
    while True:
        rows = session.scalars(
            select(AuditLog).where(AuditLog.id > last_id).order_by(AuditLog.id).limit(batch)
        ).all()
        if not rows:
            return ChainReport(True, checked)
        for row in rows:
            if row.prev_hash != prev:
                return ChainReport(False, checked, row.id, "link to previous entry is broken")
            expected = _digest(
                prev,
                _canonical(
                    row.at, row.actor_kind, row.actor_key, row.action, row.object_type,
                    row.object_id, row.detail,
                ),
            )  # fmt: skip
            if row.hash != expected:
                return ChainReport(False, checked, row.id, "entry content was changed")
            prev, checked, last_id = row.hash, checked + 1, row.id
