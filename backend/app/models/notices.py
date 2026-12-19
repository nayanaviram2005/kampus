"""Targeted notices and what happened to each recipient."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Stamped


class Notice(Base, Stamped):
    __tablename__ = "notice"
    __table_args__ = (
        CheckConstraint("status IN ('draft','scheduled','published','withdrawn')", name="status"),
        CheckConstraint("priority IN ('normal','important','urgent')", name="priority"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    author_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    title_or: Mapped[str | None] = mapped_column(String(160))  # Odia versions, optional
    body_or: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(10), default="normal")
    requires_ack: Mapped[bool] = mapped_column(default=False)
    audience: Mapped[dict] = mapped_column(JSONB)  # the filters the author chose
    status: Mapped[str] = mapped_column(String(10), default="draft")
    publish_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    audience_size: Mapped[int] = mapped_column(Integer, default=0)


class NoticeRecipient(Base):
    """One row per person the notice was sent to: the answer to "did they get it, read it, act"."""

    __tablename__ = "notice_recipient"
    __table_args__ = (
        CheckConstraint("recipient_kind IN ('student','staff')", name="recipient_kind"),
        Index("ix_notice_recipient_person", "recipient_kind", "recipient_id"),
    )

    notice_id: Mapped[int] = mapped_column(ForeignKey("notice.id"), primary_key=True)
    recipient_kind: Mapped[str] = mapped_column(String(8), primary_key=True)
    recipient_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
