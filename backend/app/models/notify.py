"""Transactional outbox: a notification is written in the same transaction as the change that
caused it, and a separate worker delivers it. A crash can lose neither the change nor the
message, and a slow SMS gateway can never slow down a request."""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

CHANNELS = ("in_app", "sms")
STATUSES = ("pending", "sent", "dead")


class Notification(Base):
    __tablename__ = "notification"
    __table_args__ = (
        CheckConstraint("recipient_kind IN ('student','staff','guardian')", name="recipient_kind"),
        CheckConstraint("channel IN ('in_app','sms')", name="channel"),
        CheckConstraint("status IN ('pending','sent','dead')", name="status"),
        CheckConstraint("language IN ('en','or','hi')", name="language"),
        # The worker's one hot query: what is due now?
        Index(
            "ix_notification_due", "next_attempt_at", postgresql_where=text("status = 'pending'")
        ),
        Index("ix_notification_inbox", "recipient_kind", "recipient_id", "created_at"),
    )  # fmt: skip

    id: Mapped[int] = mapped_column(primary_key=True)
    recipient_kind: Mapped[str] = mapped_column(String(8))
    recipient_id: Mapped[int] = mapped_column(Integer)
    channel: Mapped[str] = mapped_column(String(8))
    template: Mapped[str] = mapped_column(String(40))
    params: Mapped[dict] = mapped_column(JSONB, default=dict)
    language: Mapped[str] = mapped_column(String(2), default="en")
    # One real-world event must notify a person on a channel once, even if the work is retried.
    dedupe_key: Mapped[str | None] = mapped_column(String(100), unique=True)
    request_id: Mapped[int | None] = mapped_column(ForeignKey("request.id"), index=True)

    status: Mapped[str] = mapped_column(String(8), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SmsMessage(Base):
    """What the simulated SMS gateway "sent". The phone simulator screen reads this table."""

    __tablename__ = "sms_message"

    id: Mapped[int] = mapped_column(primary_key=True)
    to_mobile: Mapped[str] = mapped_column(String(15), index=True)
    body: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    notification_id: Mapped[int | None] = mapped_column(ForeignKey("notification.id"))


class AppFlag(Base):
    """Small switches shared by every process (the API and the worker), e.g. "the SMS gateway is
    down" for the demo. Kept in the database because a Python variable is per process."""

    __tablename__ = "app_flag"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[bool] = mapped_column(Boolean, default=False)
