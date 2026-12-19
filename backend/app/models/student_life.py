"""Timetable, class notices, exams, assignments, mess, library, lost and found, placements."""

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Stamped

# ---------------------------------------------------------------- timetable and class notices


class TimetableSlot(Base):
    __tablename__ = "timetable_slot"
    __table_args__ = (
        UniqueConstraint("teaching_id", "weekday", "period"),
        CheckConstraint("weekday BETWEEN 0 AND 5", name="weekday"),
        CheckConstraint("period BETWEEN 1 AND 10", name="period"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    teaching_id: Mapped[int] = mapped_column(ForeignKey("teaching.id"), index=True)
    weekday: Mapped[int] = mapped_column(Integer)  # 0 = Monday
    period: Mapped[int] = mapped_column(Integer)
    room: Mapped[str | None] = mapped_column(String(30))


class ClassNotice(Base, Stamped):
    """A message from the teacher to the section: a cancelled class, new room, material, a test."""

    __tablename__ = "class_notice"
    __table_args__ = (
        CheckConstraint("kind IN ('notice','cancelled','rescheduled','material')", name="kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    teaching_id: Mapped[int] = mapped_column(ForeignKey("teaching.id"), index=True)
    kind: Mapped[str] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(String(140))
    body: Mapped[str] = mapped_column(Text, default="")
    on_date: Mapped[date | None] = mapped_column(Date)  # the class it is about
    created_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))


# ---------------------------------------------------------------- leave


class LeaveApplication(Base):
    """Approved leave, kept so attendance can show L for the days it covers."""

    __tablename__ = "leave_day"

    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("request.id"), index=True)


# ---------------------------------------------------------------- exams


class ExamSchedule(Base, Stamped):
    __tablename__ = "exam_schedule"
    __table_args__ = (
        CheckConstraint("kind IN ('internal','semester')", name="kind"),
        CheckConstraint("status IN ('draft','open','closed')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(8))
    branch_id: Mapped[int] = mapped_column(ForeignKey("branch.id"), index=True)
    semester: Mapped[int] = mapped_column(Integer)
    reg_closes: Mapped[date | None] = mapped_column(Date)
    min_attendance: Mapped[int] = mapped_column(Integer, default=75)
    status: Mapped[str] = mapped_column(String(8), default="draft")
    created_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))


class ExamPaper(Base):
    __tablename__ = "exam_paper"
    __table_args__ = (UniqueConstraint("exam_id", "subject_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exam_schedule.id"), index=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subject.id"))
    day: Mapped[date] = mapped_column(Date)
    start: Mapped[str] = mapped_column(String(5))  # HH:MM
    minutes: Mapped[int] = mapped_column(Integer, default=180)
    venue: Mapped[str | None] = mapped_column(String(60))


class ExamRegistration(Base, Stamped):
    __tablename__ = "exam_registration"
    __table_args__ = (CheckConstraint("status IN ('registered','withheld')", name="status"),)

    exam_id: Mapped[int] = mapped_column(ForeignKey("exam_schedule.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), primary_key=True, index=True)
    status: Mapped[str] = mapped_column(String(10))
    reason: Mapped[str | None] = mapped_column(String(300))
    overridden_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))


# ---------------------------------------------------------------- assignments


class Assignment(Base, Stamped):
    __tablename__ = "assignment"

    id: Mapped[int] = mapped_column(primary_key=True)
    teaching_id: Mapped[int] = mapped_column(ForeignKey("teaching.id"), index=True)
    title: Mapped[str] = mapped_column(String(140))
    description: Mapped[str] = mapped_column(Text, default="")
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    max_marks: Mapped[int] = mapped_column(Integer, default=10)
    allow_late: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))


class Submission(Base, Stamped):
    __tablename__ = "submission"
    __table_args__ = (UniqueConstraint("assignment_id", "student_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(ForeignKey("assignment.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    answer: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str | None] = mapped_column(String(300))
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    late: Mapped[bool] = mapped_column(Boolean, default=False)
    marks: Mapped[float | None] = mapped_column(Numeric(5, 2))
    feedback: Mapped[str | None] = mapped_column(String(500))
    graded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------------------------------------------------------------- mess


class MessMenu(Base):
    __tablename__ = "mess_menu"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday"),
        CheckConstraint("meal IN ('breakfast','lunch','snacks','dinner')", name="meal"),
    )

    mess_id: Mapped[int] = mapped_column(ForeignKey("mess.id"), primary_key=True)
    weekday: Mapped[int] = mapped_column(Integer, primary_key=True)
    meal: Mapped[str] = mapped_column(String(10), primary_key=True)
    items: Mapped[str] = mapped_column(String(300))


class MessFeedback(Base, Stamped):
    __tablename__ = "mess_feedback"
    __table_args__ = (
        UniqueConstraint("student_id", "day", "meal"),
        CheckConstraint("rating BETWEEN 1 AND 5", name="rating"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    mess_id: Mapped[int] = mapped_column(ForeignKey("mess.id"), index=True)
    day: Mapped[date] = mapped_column(Date)
    meal: Mapped[str] = mapped_column(String(10))
    rating: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(String(300))


class MessRebate(Base, Stamped):
    __tablename__ = "mess_rebate"
    __table_args__ = (
        CheckConstraint("status IN ('requested','approved','rejected','withdrawn')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    from_day: Mapped[date] = mapped_column(Date)
    to_day: Mapped[date] = mapped_column(Date)
    days: Mapped[int] = mapped_column(Integer)
    amount: Mapped[int] = mapped_column(Integer)  # whole rupees
    reason: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(10), default="requested")
    decided_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    note: Mapped[str | None] = mapped_column(String(200))


# ---------------------------------------------------------------- library


class Book(Base, Stamped):
    __tablename__ = "book"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200), index=True)
    author: Mapped[str] = mapped_column(String(120))
    isbn: Mapped[str | None] = mapped_column(String(20))
    copies: Mapped[int] = mapped_column(Integer, default=1)
    shelf: Mapped[str | None] = mapped_column(String(20))


class Loan(Base, Stamped):
    __tablename__ = "loan"

    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("book.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    issued_on: Mapped[date] = mapped_column(Date)
    due_on: Mapped[date] = mapped_column(Date)
    returned_on: Mapped[date | None] = mapped_column(Date)
    renewals: Mapped[int] = mapped_column(Integer, default=0)
    fine_paid: Mapped[bool] = mapped_column(Boolean, default=False)


class BookHold(Base):
    __tablename__ = "book_hold"

    book_id: Mapped[int] = mapped_column(ForeignKey("book.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# ---------------------------------------------------------------- lost and found


class LostFound(Base, Stamped):
    __tablename__ = "lost_found"
    __table_args__ = (
        CheckConstraint("kind IN ('lost','found')", name="kind"),
        CheckConstraint("status IN ('open','claimed','closed')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(5))
    title: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(String(500), default="")
    place: Mapped[str | None] = mapped_column(String(100))
    day: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(7), default="open")
    holding: Mapped[str | None] = mapped_column(String(100))  # "with the guard at Gate 1"
    posted_by_student_id: Mapped[int | None] = mapped_column(ForeignKey("student.id"))
    posted_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    claimed_by_student_id: Mapped[int | None] = mapped_column(ForeignKey("student.id"))
    claim_note: Mapped[str | None] = mapped_column(String(300))


# ---------------------------------------------------------------- placements and internships


class Opportunity(Base, Stamped):
    __tablename__ = "opportunity"
    __table_args__ = (
        CheckConstraint("kind IN ('placement','internship','workshop')", name="kind"),
        CheckConstraint("status IN ('open','closed')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))
    company: Mapped[str] = mapped_column(String(100))
    title: Mapped[str] = mapped_column(String(140))
    description: Mapped[str] = mapped_column(Text, default="")
    branch_codes: Mapped[list] = mapped_column(JSONB, default=list)  # empty = every branch
    min_year: Mapped[int] = mapped_column(Integer, default=1)
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    apply_url: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(6), default="open")
    created_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))


class OpportunityApplication(Base, Stamped):
    __tablename__ = "opportunity_application"
    __table_args__ = (
        CheckConstraint(
            "status IN ('applied','shortlisted','selected','rejected','withdrawn')", name="status"
        ),
    )

    opportunity_id: Mapped[int] = mapped_column(ForeignKey("opportunity.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), primary_key=True, index=True)
    note: Mapped[str] = mapped_column(String(500), default="")
    status: Mapped[str] = mapped_column(String(11), default="applied")
