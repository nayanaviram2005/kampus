"""The shared request engine's tables: requests, their history, the audit chain, idempotency."""

from datetime import datetime

from sqlalchemy import (
    DDL,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Sequence,
    String,
    Text,
    event,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Stamped

PRIORITIES = ("low", "normal", "high", "urgent")
reference_seq = Sequence("request_reference_seq", metadata=Base.metadata)


class Request(Base, Stamped):
    """One complaint, gate pass or certificate request. Kind-specific fields live in payload."""

    __tablename__ = "request"
    __table_args__ = (
        CheckConstraint("priority IN ('low','normal','high','urgent')", name="priority"),
        CheckConstraint("escalation_level >= 0", name="escalation_level"),
        Index("ix_request_requester_status", "requester_student_id", "status"),
        Index("ix_request_kind_status", "kind", "status"),
        # The overdue sweep only ever looks at open requests with a deadline.
        Index(
            "ix_request_sla_open", "sla_due_at", postgresql_where=text("closed_at IS NULL"),
        ),
    )  # fmt: skip

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(24), unique=True)
    kind: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30))
    priority: Mapped[str] = mapped_column(String(8), default="normal")
    requester_student_id: Mapped[int] = mapped_column(ForeignKey("student.id"))
    assignee_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"), index=True)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)

    sla_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sla_breached_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    escalation_level: Mapped[int] = mapped_column(Integer, default=0)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)  # bumped on every change


class RequestEvent(Base):
    """Append-only timeline of one request: what happened, who did it, when."""

    __tablename__ = "request_event"

    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("request.id"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    action: Mapped[str] = mapped_column(String(30))
    from_status: Mapped[str | None] = mapped_column(String(30))
    to_status: Mapped[str] = mapped_column(String(30))
    actor_kind: Mapped[str] = mapped_column(String(10))
    actor_key: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(Text)


class AuditLog(Base):
    """Tamper-evident record of who did what. Each row's hash covers the previous row's hash,
    so changing or removing any row breaks every hash after it. UPDATE and DELETE are also
    refused by a database trigger."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actor_kind: Mapped[str] = mapped_column(String(10))
    actor_key: Mapped[str] = mapped_column(String(20))
    action: Mapped[str] = mapped_column(String(40))
    object_type: Mapped[str] = mapped_column(String(30))
    object_id: Mapped[str] = mapped_column(String(40))
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64), unique=True)


class IdempotencyKey(Base):
    """A client-chosen key makes a retried request safe: same key, same answer, one effect."""

    __tablename__ = "idempotency_key"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_kind: Mapped[str] = mapped_column(String(10))
    actor_key: Mapped[str] = mapped_column(String(20))
    key: Mapped[str] = mapped_column(String(80))
    fingerprint: Mapped[str] = mapped_column(String(64))  # hash of what was asked
    response: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("uq_idempotency_actor_key", "actor_kind", "actor_key", "key", unique=True),
    )


AUDIT_IMMUTABLE_SQL = """
CREATE FUNCTION audit_log_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only';
END;
$$ LANGUAGE plpgsql;
"""
AUDIT_TRIGGER_SQL = """
CREATE TRIGGER audit_log_no_change BEFORE UPDATE OR DELETE ON audit_log
FOR EACH ROW EXECUTE FUNCTION audit_log_immutable();
"""
# Same protection when tables come from create_all (tests) as from the migration.
event.listen(AuditLog.__table__, "after_create", DDL(AUDIT_IMMUTABLE_SQL))
event.listen(AuditLog.__table__, "after_create", DDL(AUDIT_TRIGGER_SQL))
