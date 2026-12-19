"""Editable reference data: codes and the academic structure."""

from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Stamped


class College(Base, Stamped):
    __tablename__ = "college"

    code: Mapped[str] = mapped_column(String(3), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    city: Mapped[str] = mapped_column(String(100))
    # Programme codes this college runs; NULL = not known, so no claim is made either way.
    programmes_offered: Mapped[list[str] | None] = mapped_column(ARRAY(String(2)))
    verified: Mapped[bool] = mapped_column(Boolean, default=False)


class Programme(Base, Stamped):
    __tablename__ = "programme"
    __table_args__ = (
        CheckConstraint("entry_type IN ('regular','lateral')", name="entry_type"),
        CheckConstraint("level IN ('UG','PG','Integrated')", name="level"),
        CheckConstraint("entry_year >= 1 AND entry_year <= total_years", name="entry_year_range"),
    )

    code: Mapped[str] = mapped_column(String(2), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    level: Mapped[str] = mapped_column(String(12))
    entry_type: Mapped[str] = mapped_column(String(8))
    total_years: Mapped[int] = mapped_column(Integer)
    entry_year: Mapped[int] = mapped_column(Integer)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)


class Discipline(Base, Stamped):
    """Teacher registration codes. A separate table from Programme on purpose."""

    __tablename__ = "discipline"
    __table_args__ = (CheckConstraint("kind IN ('programme','discipline','legacy')", name="kind"),)

    code: Mapped[str] = mapped_column(String(2), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(12))
    verified: Mapped[bool] = mapped_column(Boolean, default=False)


class Department(Base, Stamped):
    __tablename__ = "department"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(10), unique=True)
    name: Mapped[str] = mapped_column(String(120))


class Branch(Base, Stamped):
    __tablename__ = "branch"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(10), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    department_id: Mapped[int] = mapped_column(ForeignKey("department.id"))

    department: Mapped[Department] = relationship()


class Section(Base, Stamped):
    """A class group for one branch and one intake year (the year of study is derived)."""

    __tablename__ = "section"
    __table_args__ = (UniqueConstraint("branch_id", "admission_year", "label"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branch.id"))
    admission_year: Mapped[int] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(3))

    branch: Mapped[Branch] = relationship()


class FeeHead(Base, Stamped):
    __tablename__ = "fee_head"
    __table_args__ = (CheckConstraint("applies_to IN ('all','hostellers','mess')", name="applies"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    applies_to: Mapped[str] = mapped_column(String(12), default="all")
