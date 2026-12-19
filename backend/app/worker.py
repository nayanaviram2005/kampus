"""Background worker: delivers queued notifications and escalates overdue requests.

Run with:  python -m app.worker        (several copies may run at once, they will not collide)
"""

import logging
import random
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.engine.requests import escalate_overdue
from app.models import Guardian, Notification, Staff, Student
from app.notify import templates
from app.notify.channels import CHANNELS, DeliveryError
from app.services import notices
from app.workflows import certificate, complaint, gatepass  # noqa: F401 (registers workflows)

log = logging.getLogger("worker")
MAX_ATTEMPTS = 6
BASE_DELAY_SECONDS = 30


def backoff(attempts: int, rng: random.Random | None = None) -> timedelta:
    """30s, 1m, 2m, 4m, 8m... with up to 20% jitter so retries do not arrive in a wave."""
    jitter = (rng or random).uniform(0.0, 0.2)  # noqa: S311
    return timedelta(seconds=BASE_DELAY_SECONDS * 2 ** max(attempts - 1, 0) * (1 + jitter))


def _mobile(session: Session, kind: str, rid: int) -> str:
    model = {"student": Student, "staff": Staff, "guardian": Guardian}[kind]
    return session.scalar(select(model.mobile).where(model.id == rid)) or ""


def process_due(session: Session, *, now: datetime | None = None, limit: int = 100) -> dict:
    """Deliver what is due. Each message is isolated in a savepoint: one failure does not undo
    the others. Returns counts, mostly for tests and logs."""
    now = now or datetime.now(UTC)
    due = session.scalars(
        select(Notification)
        .where(Notification.status == "pending", Notification.next_attempt_at <= now)
        .order_by(Notification.next_attempt_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    result = {"sent": 0, "retry": 0, "dead": 0}
    for n in due:
        try:
            with session.begin_nested():
                text = templates.render(n.template, n.language, n.params)
                CHANNELS[n.channel].deliver(
                    session, n, text=text, mobile=_mobile(session, n.recipient_kind, n.recipient_id)
                )
            n.status, n.sent_at, n.last_error = "sent", now, None
            if n.channel == "in_app":
                n.delivered_at = None  # in-app counts as delivered when the person opens it
            else:
                n.delivered_at = now  # an accepted SMS is our best "delivered"
            result["sent"] += 1
        except DeliveryError as exc:
            n.attempts += 1
            n.last_error = str(exc)[:500]
            if n.attempts >= MAX_ATTEMPTS:
                n.status = "dead"
                result["dead"] += 1
            else:
                n.next_attempt_at = now + backoff(n.attempts)
                result["retry"] += 1
        except (KeyError, ValueError, IndexError) as exc:  # bad template/params: retrying is futile
            n.status, n.last_error = "dead", f"{type(exc).__name__}: {exc}"[:500]
            result["dead"] += 1
    session.flush()
    return result


def run_forever(interval: float = 2.0) -> None:  # pragma: no cover
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    log.info("worker started")
    while True:
        try:
            with SessionLocal() as session:
                sent = process_due(session)
                escalated = (
                    escalate_overdue(session)
                    + complaint.auto_close_stale(session)
                    + gatepass.expire_unused(session)
                    + notices.publish_due(session)
                )
                session.commit()
            if any(sent.values()) or escalated:
                log.info("notifications %s, escalated %d", sent, escalated)
        except Exception:
            log.exception("worker pass failed; continuing")
        time.sleep(interval)


if __name__ == "__main__":  # pragma: no cover
    run_forever()
