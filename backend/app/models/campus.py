"""Physical campus: gates, messes, hostels, rooms, beds, assets and student dues."""

from datetime import date, time

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Stamped


class Gate(Base, Stamped):
    __tablename__ = "gate"
    __table_args__ = (CheckConstraint("kind IN ('main','hostel')", name="kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    kind: Mapped[str] = mapped_column(String(8))


class Mess(Base, Stamped):
    __tablename__ = "mess"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    capacity: Mapped[int] = mapped_column(Integer)
    vendor: Mapped[str | None] = mapped_column(String(120))


class Hostel(Base, Stamped):
    __tablename__ = "hostel"
    __table_args__ = (CheckConstraint("gender_scope IN ('M','F')", name="gender_scope"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    gender_scope: Mapped[str] = mapped_column(String(1))
    curfew_time: Mapped[time] = mapped_column(Time)
    gate_id: Mapped[int | None] = mapped_column(ForeignKey("gate.id"))
    mess_id: Mapped[int | None] = mapped_column(ForeignKey("mess.id"))

    gate: Mapped[Gate | None] = relationship()
    mess: Mapped[Mess | None] = relationship()


class Block(Base, Stamped):
    __tablename__ = "block"
    __table_args__ = (UniqueConstraint("hostel_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    hostel_id: Mapped[int] = mapped_column(ForeignKey("hostel.id"))
    name: Mapped[str] = mapped_column(String(20))
    floors: Mapped[int] = mapped_column(Integer)

    hostel: Mapped[Hostel] = relationship()


class Room(Base, Stamped):
    __tablename__ = "room"
    __table_args__ = (
        UniqueConstraint("block_id", "number"),
        CheckConstraint("capacity >= 1", name="capacity"),
        CheckConstraint("status IN ('active','closed')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    block_id: Mapped[int] = mapped_column(ForeignKey("block.id"))
    floor: Mapped[int] = mapped_column(Integer)
    number: Mapped[str] = mapped_column(String(10))
    capacity: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(8), default="active")

    block: Mapped[Block] = relationship()


class Bed(Base, Stamped):
    __tablename__ = "bed"
    __table_args__ = (UniqueConstraint("room_id", "label"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("room.id"))
    label: Mapped[str] = mapped_column(String(4))

    room: Mapped[Room] = relationship()


class BedAllotment(Base, Stamped):
    """History of who slept where. The current allotment is the row with no to_date."""

    __tablename__ = "bed_allotment"
    __table_args__ = (
        CheckConstraint("to_date IS NULL OR to_date >= from_date", name="dates"),
        # One current occupant per bed, and one current bed per student.
        Index("uq_bed_allotment_current_bed", "bed_id", unique=True,
              postgresql_where=text("to_date IS NULL")),
        Index("uq_bed_allotment_current_student", "student_id", unique=True,
              postgresql_where=text("to_date IS NULL")),
    )  # fmt: skip

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"))
    bed_id: Mapped[int] = mapped_column(ForeignKey("bed.id"))
    from_date: Mapped[date] = mapped_column(Date)
    to_date: Mapped[date | None] = mapped_column(Date)

    student: Mapped["Student"] = relationship(back_populates="allotments")  # noqa: F821
    bed: Mapped[Bed] = relationship()


class Asset(Base, Stamped):
    __tablename__ = "asset"
    __table_args__ = (
        CheckConstraint("status IN ('working','faulty','under_repair','retired')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tag: Mapped[str] = mapped_column(String(40), unique=True)
    asset_type: Mapped[str] = mapped_column(String(30))
    room_id: Mapped[int | None] = mapped_column(ForeignKey("room.id"), index=True)
    purchase_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(12), default="working")

    room: Mapped[Room | None] = relationship()


class StudentDue(Base, Stamped):
    """What a student owes for one fee head in one academic year (whole rupees)."""

    __tablename__ = "student_due"
    __table_args__ = (
        UniqueConstraint("student_id", "fee_head_id", "academic_year"),
        CheckConstraint("amount_due >= 0 AND amount_paid >= 0", name="amounts"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    fee_head_id: Mapped[int] = mapped_column(ForeignKey("fee_head.id"))
    academic_year: Mapped[str] = mapped_column(String(9))  # e.g. "2026-27"
    amount_due: Mapped[int] = mapped_column(Integer)
    amount_paid: Mapped[int] = mapped_column(Integer, default=0)
    due_date: Mapped[date] = mapped_column(Date)

    student: Mapped["Student"] = relationship()  # noqa: F821
    fee_head: Mapped["FeeHead"] = relationship()  # noqa: F821
