"""Tables shared by the college sections: charges, exam backs and rechecks, and the service desk.

A *charge* is money one section asks of a student (a back-paper fee, an ID-card fee). It is paid at
Accounts like any other fee and, once paid, sends the student back to the section that raised it.
"""

from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Stamped

CHARGE_STATES = ("awaiting", "paid", "cancelled")
WINDOW_KINDS = ("back", "recheck")
REQUEST_STATES = (
    "awaiting_payment", "submitted", "in_progress", "needs_info", "completed", "rejected",
    "cancelled",
)  # fmt: skip


class ChargeRate(Base, Stamped):
    """What a section charges, kept as data because it changes every year and course.

    A rate may be limited to a branch and/or an admission year; the most specific active one wins.
    """

    __tablename__ = "charge_rate"
    __table_args__ = (CheckConstraint("amount >= 0", name="amount"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), index=True)
    name: Mapped[str] = mapped_column(String(100))
    section: Mapped[str] = mapped_column(String(20))
    amount: Mapped[int] = mapped_column(Integer)
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branch.id"))
    admission_year: Mapped[int | None] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(default=True)


class SectionCharge(Base, Stamped):
    __tablename__ = "section_charge"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount"),
        CheckConstraint("status IN ('awaiting','paid','cancelled')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    section: Mapped[str] = mapped_column(String(20))  # the section that asked for the money
    kind: Mapped[str] = mapped_column(String(30))  # back_registration, recheck, service
    description: Mapped[str] = mapped_column(String(200))
    lines: Mapped[list] = mapped_column(JSONB, default=list)  # [{label, amount}]
    amount: Mapped[int] = mapped_column(Integer)
    return_path: Mapped[str] = mapped_column(String(120))  # where the student goes once paid
    source_type: Mapped[str] = mapped_column(String(30))
    source_id: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="awaiting")
    payment_id: Mapped[int | None] = mapped_column(ForeignKey("payment.id"))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------------------------------------------------------------- exam backs and rechecks


class BacklogSubject(Base, Stamped):
    """A subject a student has still to clear. One row per student and subject code."""

    __tablename__ = "backlog_subject"
    __table_args__ = (
        UniqueConstraint("student_id", "subject_code"),
        CheckConstraint("status IN ('pending','cleared')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    subject_code: Mapped[str] = mapped_column(String(12))
    subject_name: Mapped[str] = mapped_column(String(120))
    semester: Mapped[int] = mapped_column(Integer)
    attempts: Mapped[int] = mapped_column(Integer, default=1)  # attempts used so far
    status: Mapped[str] = mapped_column(String(8), default="pending")
    source: Mapped[str] = mapped_column(String(10), default="result")  # result | entered
    cleared_on: Mapped[date | None] = mapped_column(Date)


class ExamWindow(Base, Stamped):
    """A period in which back-paper registrations or recheck requests are taken."""

    __tablename__ = "exam_window"
    __table_args__ = (
        CheckConstraint("kind IN ('back','recheck')", name="kind"),
        CheckConstraint("status IN ('open','closed')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(8))
    title: Mapped[str] = mapped_column(String(120))
    academic_year: Mapped[str] = mapped_column(String(9))
    opens_on: Mapped[date] = mapped_column(Date)
    closes_on: Mapped[date] = mapped_column(Date)
    exam_starts_on: Mapped[date | None] = mapped_column(Date)
    max_subjects: Mapped[int] = mapped_column(Integer, default=10)
    status: Mapped[str] = mapped_column(String(8), default="open")
    created_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))


class BackRegistration(Base, Stamped):
    """One student's back-paper registration in one window; the subjects are in the items."""

    __tablename__ = "back_registration"
    __table_args__ = (
        UniqueConstraint("window_id", "student_id"),
        CheckConstraint(
            "status IN ('awaiting_payment','confirmed','cancelled')", name="status"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    window_id: Mapped[int] = mapped_column(ForeignKey("exam_window.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="awaiting_payment")
    charge_id: Mapped[int | None] = mapped_column(ForeignKey("section_charge.id"))
    total: Mapped[int] = mapped_column(Integer, default=0)


class BackItem(Base):
    __tablename__ = "back_item"

    registration_id: Mapped[int] = mapped_column(
        ForeignKey("back_registration.id"), primary_key=True
    )
    subject_code: Mapped[str] = mapped_column(String(12), primary_key=True)
    subject_name: Mapped[str] = mapped_column(String(120))
    semester: Mapped[int] = mapped_column(Integer)
    fee: Mapped[int] = mapped_column(Integer)
    attempt: Mapped[int] = mapped_column(Integer, default=2)
    result: Mapped[str | None] = mapped_column(String(8))  # pass | fail, once the paper is marked


class RecheckRequest(Base, Stamped):
    """A request to have one subject's answer script rechecked, with or without a photocopy."""

    __tablename__ = "recheck_request"
    __table_args__ = (
        CheckConstraint("kind IN ('recheck','recheck_copy')", name="kind"),
        CheckConstraint(
            "status IN ('awaiting_payment','paid','done','cancelled')", name="status"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    window_id: Mapped[int] = mapped_column(ForeignKey("exam_window.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    subject_code: Mapped[str] = mapped_column(String(12))
    subject_name: Mapped[str] = mapped_column(String(120))
    semester: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(12))
    fee: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="awaiting_payment")
    charge_id: Mapped[int | None] = mapped_column(ForeignKey("section_charge.id"))
    old_marks: Mapped[int | None] = mapped_column(Integer)
    new_marks: Mapped[int | None] = mapped_column(Integer)
    outcome: Mapped[str | None] = mapped_column(String(10))  # changed | unchanged
    note: Mapped[str | None] = mapped_column(String(300))
    copy_ready: Mapped[bool] = mapped_column(default=False)  # the photocopy can be collected
    decided_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))


# ---------------------------------------------------------------- the service desk


class ServiceRequest(Base, Stamped):
    """A request a student makes to a section from the section's catalogue (ID card, NOC, ...)."""

    __tablename__ = "service_request"
    __table_args__ = (
        CheckConstraint(
            "status IN ('awaiting_payment','submitted','in_progress','needs_info',"
            "'completed','rejected','cancelled')",
            name="status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(20), unique=True)
    student_id: Mapped[int | None] = mapped_column(ForeignKey("student.id"), index=True)
    staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"), index=True)
    section: Mapped[str] = mapped_column(String(20), index=True)
    type: Mapped[str] = mapped_column(String(30))
    answers: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="submitted")
    charge_id: Mapped[int | None] = mapped_column(ForeignKey("section_charge.id"))
    note: Mapped[str | None] = mapped_column(String(400))  # the section's message to the student
    history: Mapped[list] = mapped_column(JSONB, default=list)
    handled_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SectionNote(Base):
    """Section-wide announcements: what each section tells its students (hours, deadlines)."""

    __tablename__ = "section_notice"

    id: Mapped[int] = mapped_column(primary_key=True)
    section: Mapped[str] = mapped_column(String(20), index=True)
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(Text)
    posted_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
