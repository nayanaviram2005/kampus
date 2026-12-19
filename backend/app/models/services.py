"""Tables for fees, scholarships, queues, transport, the student forum, safety and consent."""

from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Sequence,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Stamped

receipt_seq = Sequence("receipt_seq", metadata=Base.metadata)

PAY_MODES = ("online", "cash", "dd", "challan", "upi", "card")


# ---------------------------------------------------------------- money


class Payment(Base, Stamped):
    """One receipt. Money is whole rupees. A wrong entry is reversed, never edited or deleted."""

    __tablename__ = "payment"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount"),
        CheckConstraint("mode IN ('online','cash','dd','challan','upi','card')", name="mode"),
        CheckConstraint("status IN ('recorded','reversed')", name="status"),
        # the same bank/gateway transaction can never be entered twice
        UniqueConstraint("mode", "txn_ref"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    receipt_no: Mapped[str] = mapped_column(String(24), unique=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    due_id: Mapped[int | None] = mapped_column(ForeignKey("student_due.id"), index=True)
    charge_id: Mapped[int | None] = mapped_column(Integer, index=True)  # a section charge
    amount: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(String(10))
    txn_ref: Mapped[str | None] = mapped_column(String(60))
    paid_by: Mapped[str | None] = mapped_column(String(120))
    received_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(10), default="recorded")
    reversed_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reversal_note: Mapped[str | None] = mapped_column(Text)
    verify_code: Mapped[str] = mapped_column(String(80))


class PaymentIntent(Base, Stamped):
    """A student started an online payment. It becomes a Payment only when the gateway confirms."""

    __tablename__ = "payment_intent"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount"),
        CheckConstraint("status IN ('pending','paid','failed','expired')", name="status"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    due_id: Mapped[int | None] = mapped_column(ForeignKey("student_due.id"))
    charge_id: Mapped[int | None] = mapped_column(Integer)  # a section charge instead of a due
    amount: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(8), default="pending")
    gateway_ref: Mapped[str | None] = mapped_column(String(60), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payment_id: Mapped[int | None] = mapped_column(ForeignKey("payment.id"))


SCHOLARSHIP_STATES = (
    "applied", "documents_pending", "verified", "sent_to_authority", "credited", "rejected",
)  # fmt: skip


class Scholarship(Base, Stamped):
    __tablename__ = "scholarship"
    __table_args__ = (
        CheckConstraint(
            "status IN ('applied','documents_pending','verified','sent_to_authority',"
            "'credited','rejected')",
            name="status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    scheme: Mapped[str] = mapped_column(String(120))
    academic_year: Mapped[str] = mapped_column(String(9))
    amount_expected: Mapped[int | None] = mapped_column(Integer)
    amount_credited: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(18), default="applied")
    note: Mapped[str | None] = mapped_column(Text)  # what the student must still bring
    history: Mapped[list] = mapped_column(JSONB, default=list)


class QueueToken(Base):
    """A place in line at a counter. Numbers restart each day per purpose."""

    __tablename__ = "queue_token"
    __table_args__ = (
        UniqueConstraint("purpose", "day", "number"),
        CheckConstraint(
            "status IN ('waiting','called','served','no_show','cancelled')", name="status"
        ),
        Index("ix_queue_token_student_day", "student_id", "day"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    purpose: Mapped[str] = mapped_column(String(16))
    day: Mapped[date] = mapped_column(Date)
    number: Mapped[int] = mapped_column(Integer)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"))
    status: Mapped[str] = mapped_column(String(10), default="waiting")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    called_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    served_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Holiday(Base):
    """Days the office is shut (besides Sundays): deadlines do not run on them."""

    __tablename__ = "holiday"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    name: Mapped[str] = mapped_column(String(80))


# ---------------------------------------------------------------- transport


class BusRoute(Base, Stamped):
    __tablename__ = "bus_route"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    stops: Mapped[list] = mapped_column(JSONB, default=list)
    morning_departure: Mapped[str | None] = mapped_column(String(5))
    evening_departure: Mapped[str | None] = mapped_column(String(5))
    notes: Mapped[str | None] = mapped_column(Text)


class BusRider(Base):
    """Which route a (day-scholar) student rides."""

    __tablename__ = "bus_rider"

    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), primary_key=True)
    route_id: Mapped[int] = mapped_column(ForeignKey("bus_route.id"), index=True)
    stop: Mapped[str | None] = mapped_column(String(80))


# ---------------------------------------------------------------- forum

FORUM_SCOPES = ("college", "hostel", "branch", "year")
FORUM_STATUSES = ("open", "escalated", "answered", "resolved", "hidden", "merged")


class ForumPost(Base, Stamped):
    __tablename__ = "forum_post"
    __table_args__ = (
        CheckConstraint("scope IN ('college','hostel','branch','year')", name="scope"),
        CheckConstraint(
            "status IN ('open','escalated','answered','resolved','hidden','merged')", name="status"
        ),
        Index("ix_forum_post_scope", "scope", "scope_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    author_student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    anonymous: Mapped[bool] = mapped_column(default=False)
    title: Mapped[str] = mapped_column(String(140))
    body: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(20), default="general")
    scope: Mapped[str] = mapped_column(String(8))
    scope_id: Mapped[int | None] = mapped_column(Integer)  # hostel, branch or admission year
    status: Mapped[str] = mapped_column(String(10), default="open")
    votes: Mapped[int] = mapped_column(Integer, default=0)  # kept in step with forum_vote
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reply_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    official_reply: Mapped[str | None] = mapped_column(Text)
    replied_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    merged_into_id: Mapped[int | None] = mapped_column(ForeignKey("forum_post.id"))
    hidden_reason: Mapped[str | None] = mapped_column(Text)


class ForumVote(Base):
    __tablename__ = "forum_vote"

    post_id: Mapped[int] = mapped_column(ForeignKey("forum_post.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ForumComment(Base, Stamped):
    __tablename__ = "forum_comment"

    id: Mapped[int] = mapped_column(primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("forum_post.id"), index=True)
    author_student_id: Mapped[int | None] = mapped_column(ForeignKey("student.id"))
    author_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    anonymous: Mapped[bool] = mapped_column(default=False)
    body: Mapped[str] = mapped_column(Text)
    hidden: Mapped[bool] = mapped_column(default=False)


class ForumReport(Base):
    """A student flagged a post or comment for the moderators."""

    __tablename__ = "forum_report"
    __table_args__ = (UniqueConstraint("post_id", "comment_id", "reporter_student_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("forum_post.id"), index=True)
    comment_id: Mapped[int | None] = mapped_column(ForeignKey("forum_comment.id"))
    reporter_student_id: Mapped[int] = mapped_column(ForeignKey("student.id"))
    reason: Mapped[str] = mapped_column(String(200))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    resolved: Mapped[bool] = mapped_column(default=False)


# ---------------------------------------------------------------- safety and consent


class SosAlert(Base, Stamped):
    __tablename__ = "sos_alert"
    __table_args__ = (
        CheckConstraint("status IN ('open','acknowledged','resolved')", name="status"),
        CheckConstraint(
            "kind IN ('medical','safety','harassment','mental_health','other')", name="kind"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    kind: Mapped[str] = mapped_column(String(14))
    note: Mapped[str | None] = mapped_column(String(300))
    place: Mapped[str | None] = mapped_column(String(160))
    latitude: Mapped[float | None]
    longitude: Mapped[float | None]
    status: Mapped[str] = mapped_column(String(12), default="open")
    acknowledged_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution_note: Mapped[str | None] = mapped_column(Text)


class RollCall(Base):
    """The warden's night roll call of one hostel."""

    __tablename__ = "roll_call"
    __table_args__ = (UniqueConstraint("hostel_id", "day"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    hostel_id: Mapped[int] = mapped_column(ForeignKey("hostel.id"))
    day: Mapped[date] = mapped_column(Date)
    taken_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    absent: Mapped[list] = mapped_column(JSONB, default=list)  # student ids marked absent
    unexplained: Mapped[list] = mapped_column(JSONB, default=list)  # absent and no pass out


class Visitor(Base):
    """A guest of a student, logged in and out at the gate."""

    __tablename__ = "visitor"

    id: Mapped[int] = mapped_column(primary_key=True)
    host_student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    relation: Mapped[str | None] = mapped_column(String(40))
    phone: Mapped[str | None] = mapped_column(String(15))
    id_last4: Mapped[str | None] = mapped_column(String(4))  # never the full ID number
    purpose: Mapped[str | None] = mapped_column(String(120))
    expected: Mapped[bool] = mapped_column(default=False)  # the student pre-registered them
    in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    logged_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


CONSENT_PURPOSES = ("sms_updates", "guardian_contact", "photo_storage", "forum_identity")


class ConsentRecord(Base):
    """What a student agreed to, and when. The latest row per purpose is the current answer."""

    __tablename__ = "consent_record"
    __table_args__ = (Index("ix_consent_student_purpose", "student_id", "purpose"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"))
    purpose: Mapped[str] = mapped_column(String(24))
    granted: Mapped[bool]
    notice_version: Mapped[str] = mapped_column(String(10))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AccessLog(Base):
    """Who looked at a student's restricted record, and why it was allowed."""

    __tablename__ = "access_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    what: Mapped[str] = mapped_column(String(40))
