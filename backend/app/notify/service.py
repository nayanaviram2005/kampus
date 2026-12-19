"""Enqueue notifications (inside the caller's transaction) and read a person's inbox."""

from collections.abc import Iterable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Guardian, Notification, Staff, Student
from app.notify import templates
from app.security.principal import Principal

Recipient = tuple[str, int]  # ("student" | "staff" | "guardian", id)


def language_of(session: Session, kind: str, rid: int) -> str:
    model = {"student": Student, "staff": Staff, "guardian": Guardian}[kind]
    return session.scalar(select(model.preferred_language).where(model.id == rid)) or "en"


SAFETY = ("sos.", "gatepass.overdue", "rollcall.")  # never held back by a text opt-out


def enqueue(
    session: Session, recipient: Recipient, template: str, params: dict | None = None, *,
    channels: Iterable[str] = ("in_app",), dedupe: str | None = None, request_id: int | None = None,
    now: datetime | None = None,
) -> int:  # fmt: skip
    """Queue one message per channel. `dedupe` makes a repeat of the same event a no-op.
    Returns how many rows were actually created."""
    if not templates.exists(template):
        raise KeyError(f"unknown template '{template}'")
    now = now or datetime.now(UTC)
    kind, rid = recipient
    lang = language_of(session, kind, rid)
    created = 0
    opted_out = False
    if kind == "student" and "sms" in channels and not template.startswith(SAFETY):
        from app.services.privacy import may_sms

        opted_out = not may_sms(session, rid)  # asked not to be texted; the app inbox still works
    for channel in channels:
        if kind == "guardian" and channel == "in_app":
            continue  # guardians have no login, so no inbox
        if channel == "sms" and opted_out:
            continue
        key = f"{dedupe}:{channel}" if dedupe else None
        stmt = (
            insert(Notification)
            .values(
                recipient_kind=kind, recipient_id=rid, channel=channel, template=template,
                params=params or {}, language=lang, dedupe_key=key, request_id=request_id,
                status="pending", attempts=0, next_attempt_at=now, created_at=now,
            )
            .on_conflict_do_nothing(index_elements=["dedupe_key"])
            .returning(Notification.id)
        )  # fmt: skip
        created += session.execute(stmt).scalar() is not None
    return created


def enqueue_bulk(
    session: Session, rows: list[dict], template: str, *, dedupe_prefix: str,
    now: datetime | None = None, chunk: int = 1000,
) -> int:  # fmt: skip
    """Queue many messages in a few statements. Each row: kind, id, language, channels, params,
    optional request_id. Used for notices that go to hundreds of people at once."""
    if not templates.exists(template):
        raise KeyError(f"unknown template '{template}'")
    now = now or datetime.now(UTC)
    values = [
        {
            "recipient_kind": r["kind"], "recipient_id": r["id"], "channel": ch,
            "template": template, "params": r["params"], "language": r["language"],
            "dedupe_key": f"{dedupe_prefix}:{r['kind']}{r['id']}:{ch}", "status": "pending",
            "attempts": 0, "next_attempt_at": now, "created_at": now,
            "request_id": r.get("request_id"),
        }
        for r in rows
        for ch in r["channels"]
    ]  # fmt: skip
    created = 0
    for i in range(0, len(values), chunk):
        res = session.execute(
            insert(Notification).values(values[i : i + chunk])
            .on_conflict_do_nothing(index_elements=["dedupe_key"])
            .returning(Notification.id)
        )  # fmt: skip
        created += len(res.all())
    return created


def inbox(session: Session, who: Principal, *, limit: int = 50) -> list[Notification]:
    """In-app messages for this person, newest first. Opening the inbox marks them delivered."""
    rows = session.scalars(
        select(Notification)
        .where(
            Notification.recipient_kind == who.kind,
            Notification.recipient_id == who.id,
            Notification.channel == "in_app",
        )
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
    ).all()
    now = datetime.now(UTC)
    for n in rows:
        n.delivered_at = n.delivered_at or now
    return list(rows)


def _own(session: Session, who: Principal, notification_id: int) -> Notification | None:
    return session.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.recipient_kind == who.kind,
            Notification.recipient_id == who.id,
        )
    )


def mark_read(session: Session, who: Principal, notification_id: int) -> bool:
    n = _own(session, who, notification_id)
    if n is None:
        return False
    now = datetime.now(UTC)
    n.delivered_at, n.read_at = n.delivered_at or now, n.read_at or now
    return True


def mark_acted(session: Session, who: Principal, notification_id: int) -> bool:
    """The person did what the message asked (acknowledged a notice, paid, collected...)."""
    n = _own(session, who, notification_id)
    if n is None:
        return False
    now = datetime.now(UTC)
    n.delivered_at, n.read_at = n.delivered_at or now, n.read_at or now
    n.acted_at = n.acted_at or now
    return True


def unread_count(session: Session, who: Principal) -> int:
    return len(
        session.scalars(
            select(Notification.id).where(
                Notification.recipient_kind == who.kind,
                Notification.recipient_id == who.id,
                Notification.channel == "in_app",
                Notification.read_at.is_(None),
            )
        ).all()
    )


__all__ = ["enqueue", "inbox", "mark_acted", "mark_read", "unread_count"]


def channels_for(student) -> tuple[str, ...]:
    """In-app always; SMS as well for feature phones and for anyone who asked for an SMS copy."""
    sms = student.device_type != "smartphone" or bool(getattr(student, "sms_also", False))
    return ("in_app", "sms") if sms else ("in_app",)
