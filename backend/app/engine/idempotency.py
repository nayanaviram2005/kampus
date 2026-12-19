"""Make retries safe. A phone on a bad network resends; the second attempt must not create a
second complaint or a second gate pass.

The caller sends a key (a fresh random string per user action). We claim the key with an
INSERT ... ON CONFLICT DO NOTHING; if another request holds it, Postgres makes us wait until
that one commits, then we return its stored answer instead of doing the work again.
"""

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import IdempotencyKey
from app.security.principal import Principal


class KeyReused(Exception):
    """The same key was used for a different request: a client bug, never silently accepted."""


def fingerprint(operation: str, body: dict) -> str:
    raw = json.dumps([operation, body], sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def run_once(
    session: Session, actor: Principal, key: str, fp: str, work: Callable[[], dict]
) -> tuple[dict, bool]:
    """Returns (response, replayed). `work` runs at most once per (actor, key); its return value
    must be JSON-serialisable. Everything happens inside the caller's transaction, so if `work`
    fails the key is released too and the client may retry."""
    claimed = session.execute(
        insert(IdempotencyKey)
        .values(
            actor_kind=actor.kind, actor_key=actor.key, key=key, fingerprint=fp,
            created_at=datetime.now(UTC),
        )
        .on_conflict_do_nothing(index_elements=["actor_kind", "actor_key", "key"])
        .returning(IdempotencyKey.id)
    ).scalar()  # fmt: skip

    row = session.scalars(
        select(IdempotencyKey).where(
            IdempotencyKey.actor_kind == actor.kind,
            IdempotencyKey.actor_key == actor.key,
            IdempotencyKey.key == key,
        )
    ).one()
    if row.fingerprint != fp:
        raise KeyReused("this key was already used for a different request")
    if claimed is None:
        return row.response or {}, True
    row.response = work()
    session.flush()
    return row.response, False
