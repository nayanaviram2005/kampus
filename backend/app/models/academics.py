"""Subjects, who teaches them to which section, the classes held, attendance and marks."""

from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Stamped


class Subject(Base, Stamped):
    __tablename__ = "subject"
    __table_args__ = (UniqueConstraint("branch_id", "code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(12))
    name: Mapped[str] = mapped_column(String(120))
    branch_id: Mapped[int] = mapped_column(ForeignKey("branch.id"))
    semester: Mapped[int] = mapped_column(Integer)
    credits: Mapped[int] = mapped_column(Integer, default=3)


class Teaching(Base, Stamped):
    """One faculty member teaching one subject to one section in one term (e.g. 2026-odd)."""

    __tablename__ = "teaching"
    __table_args__ = (UniqueConstraint("subject_id", "section_id", "term"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subject.id"))
    section_id: Mapped[int] = mapped_column(ForeignKey("section.id"), index=True)
    faculty_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"), index=True)
    term: Mapped[str] = mapped_column(String(10))


class ClassSession(Base, Stamped):
    """A class that was held: the unit attendance is taken against."""

    __tablename__ = "class_session"
    __table_args__ = (
        UniqueConstraint("teaching_id", "day", "period"),
        CheckConstraint("period BETWEEN 1 AND 10", name="period"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    teaching_id: Mapped[int] = mapped_column(ForeignKey("teaching.id"), index=True)
    day: Mapped[date] = mapped_column(Date)
    period: Mapped[int] = mapped_column(Integer)
    topic: Mapped[str | None] = mapped_column(String(160))
    logged_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))


class AttendanceMark(Base):
    __tablename__ = "attendance_mark"
    __table_args__ = (CheckConstraint("status IN ('P','A','L')", name="status"),)

    session_id: Mapped[int] = mapped_column(ForeignKey("class_session.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), primary_key=True, index=True)
    status: Mapped[str] = mapped_column(String(1))  # Present, Absent, on approved Leave


class Component(Base, Stamped):
    """One graded thing: Internal 1, Mid-semester, Assignment, End-semester."""

    __tablename__ = "component"
    __table_args__ = (
        UniqueConstraint("teaching_id", "name"),
        CheckConstraint("kind IN ('internal','semester')", name="kind"),
        CheckConstraint("status IN ('draft','published')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    teaching_id: Mapped[int] = mapped_column(ForeignKey("teaching.id"), index=True)
    name: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(8))
    max_marks: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(9), default="draft")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Mark(Base):
    __tablename__ = "mark"

    component_id: Mapped[int] = mapped_column(ForeignKey("component.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), primary_key=True, index=True)
    marks: Mapped[float | None] = mapped_column(Numeric(5, 2))  # None = absent
