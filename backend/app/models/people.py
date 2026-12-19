"""People: students, staff, guardians and the links between them.

Anything derivable from an ID (admission year, programme, entry type, batch, current semester,
issuing college) is NOT stored here. See app/ids/.
"""

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Stamped
from app.models.campus import BedAllotment, Mess
from app.models.reference import Branch, Department, Section

ROLES = (
    "faculty", "hod", "proctor", "warden", "clerk", "accounts",
    "guard", "technician", "mess_manager", "admin", "super_admin",
    "principal", "vice_principal", "librarian", "grievance",
    "exam_cell", "placement", "tech_admin", "health", "estates", "stores", "hr_officer",
    "activities", "research", "alumni",
)  # fmt: skip
_ROLE_LIST = ",".join(f"'{r}'" for r in ROLES)


class Student(Base, Stamped):
    __tablename__ = "student"
    __table_args__ = (
        CheckConstraint("registration_no ~ '^[0-9]{10}$'", name="registration_no_format"),
        CheckConstraint("gender IN ('M','F','O')", name="gender"),
        CheckConstraint("preferred_language IN ('en','or','hi')", name="language"),
        CheckConstraint("device_type IN ('smartphone','feature_phone','shared')", name="device"),
        CheckConstraint(
            "academic_status IN ('active','detained','suspended','dropped','passed_out')",
            name="academic_status",
        ),
        CheckConstraint("residence_type IN ('hosteller','day_scholar')", name="residence_type"),
        Index("ix_student_branch_section", "branch_id", "section_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    registration_no: Mapped[str] = mapped_column(String(10), unique=True)  # the typed/scanned key

    # identity
    full_name: Mapped[str] = mapped_column(String(120))
    date_of_birth: Mapped[date] = mapped_column(Date)
    gender: Mapped[str] = mapped_column(String(1))
    photo_url: Mapped[str | None] = mapped_column(String(300))
    blood_group: Mapped[str | None] = mapped_column(String(3))
    mobile: Mapped[str] = mapped_column(String(15))
    alt_mobile: Mapped[str | None] = mapped_column(String(15))
    college_email: Mapped[str] = mapped_column(String(120), unique=True)
    personal_email: Mapped[str | None] = mapped_column(String(120))
    preferred_language: Mapped[str] = mapped_column(String(2), default="en")
    device_type: Mapped[str] = mapped_column(String(14), default="smartphone")
    # a smartphone user may still ask for an SMS copy of important messages
    sms_also: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    accessibility_needs: Mapped[str | None] = mapped_column(Text)

    # admission and academics
    first_admission_date: Mapped[date] = mapped_column(Date)
    admission_quota: Mapped[str | None] = mapped_column(String(30))
    branch_id: Mapped[int] = mapped_column(ForeignKey("branch.id"))
    section_id: Mapped[int | None] = mapped_column(ForeignKey("section.id"))
    class_roll_no: Mapped[int | None] = mapped_column(Integer)
    academic_status: Mapped[str] = mapped_column(String(12), default="active")
    proctor_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"), index=True)
    backlog_count: Mapped[int] = mapped_column(Integer, default=0)
    cgpa: Mapped[float | None] = mapped_column(Numeric(4, 2))

    # residence
    residence_type: Mapped[str] = mapped_column(String(12))
    mess_id: Mapped[int | None] = mapped_column(ForeignKey("mess.id"))
    curfew_category: Mapped[str | None] = mapped_column(String(20))
    permanent_address: Mapped[str] = mapped_column(Text)
    permanent_district: Mapped[str | None] = mapped_column(String(60))
    permanent_state: Mapped[str | None] = mapped_column(String(60))
    permanent_pin: Mapped[str | None] = mapped_column(String(6))
    local_address: Mapped[str | None] = mapped_column(Text)

    # record keeping
    consent_recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    import_source: Mapped[str | None] = mapped_column(String(40))

    branch: Mapped[Branch] = relationship()
    section: Mapped[Section | None] = relationship()
    proctor: Mapped["Staff | None"] = relationship(foreign_keys=[proctor_id])
    mess: Mapped[Mess | None] = relationship()
    guardian_links: Mapped[list["StudentGuardian"]] = relationship(
        back_populates="student", cascade="all, delete-orphan"
    )
    allotments: Mapped[list[BedAllotment]] = relationship(back_populates="student")
    restricted: Mapped["StudentRestricted | None"] = relationship(
        back_populates="student", uselist=False, cascade="all, delete-orphan"
    )


class StudentRestricted(Base, Stamped):
    """Sensitive fields kept apart so ordinary queries never touch them."""

    __tablename__ = "student_restricted"

    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), primary_key=True)
    category: Mapped[str | None] = mapped_column(String(30))
    disciplinary_notes: Mapped[str | None] = mapped_column(Text)

    student: Mapped[Student] = relationship(back_populates="restricted")


class Staff(Base, Stamped):
    __tablename__ = "staff"
    __table_args__ = (
        CheckConstraint("staff_kind IN ('teacher','non_teaching')", name="kind"),
        CheckConstraint("gender IN ('M','F','O')", name="gender"),
        CheckConstraint(
            "employment_type IN ('permanent','contract','visiting')", name="employment"
        ),
        CheckConstraint("status IN ('active','on_leave','resigned')", name="status"),
        CheckConstraint("preferred_language IN ('en','or','hi')", name="language"),
        CheckConstraint("two_factor_method IN ('none','sms_otp','totp')", name="two_factor"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # BPUT teacher ID for teachers, college-issued code (e.g. TAT-GRD-0007) for everyone else.
    staff_code: Mapped[str] = mapped_column(String(20), unique=True)
    staff_kind: Mapped[str] = mapped_column(String(12))

    full_name: Mapped[str] = mapped_column(String(120))
    date_of_birth: Mapped[date] = mapped_column(Date)
    gender: Mapped[str] = mapped_column(String(1))
    photo_url: Mapped[str | None] = mapped_column(String(300))
    mobile: Mapped[str] = mapped_column(String(15))
    email: Mapped[str] = mapped_column(String(120), unique=True)
    preferred_language: Mapped[str] = mapped_column(String(2), default="en")

    department_id: Mapped[int | None] = mapped_column(ForeignKey("department.id"))
    designation: Mapped[str] = mapped_column(String(60))
    employment_type: Mapped[str] = mapped_column(String(10), default="permanent")
    joining_date: Mapped[date] = mapped_column(Date)  # stored: it cannot be derived from the ID
    status: Mapped[str] = mapped_column(String(10), default="active")
    reports_to_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    delegate_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    qualification: Mapped[str | None] = mapped_column(String(80))
    specialisation: Mapped[str | None] = mapped_column(String(120))
    workload_cap: Mapped[int | None] = mapped_column(Integer)
    two_factor_method: Mapped[str] = mapped_column(String(8), default="none")
    import_source: Mapped[str | None] = mapped_column(String(40))

    department: Mapped[Department | None] = relationship()
    reports_to: Mapped["Staff | None"] = relationship(
        remote_side="Staff.id", foreign_keys=[reports_to_id]
    )
    roles: Mapped[list["StaffRole"]] = relationship(
        back_populates="staff", cascade="all, delete-orphan"
    )


class StaffRole(Base, Stamped):
    """One person can hold several roles; each role can carry the scope it applies to."""

    __tablename__ = "staff_role"
    __table_args__ = (
        CheckConstraint(f"role IN ({_ROLE_LIST})", name="role"),
        UniqueConstraint(
            "staff_id", "role", "hostel_id", "department_id", "gate_id", "mess_id", "trade",
            postgresql_nulls_not_distinct=True,
        ),
    )  # fmt: skip

    id: Mapped[int] = mapped_column(primary_key=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"), index=True)
    role: Mapped[str] = mapped_column(String(14))
    hostel_id: Mapped[int | None] = mapped_column(ForeignKey("hostel.id"))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("department.id"))
    gate_id: Mapped[int | None] = mapped_column(ForeignKey("gate.id"))
    mess_id: Mapped[int | None] = mapped_column(ForeignKey("mess.id"))
    trade: Mapped[str | None] = mapped_column(String(20))  # technicians: electrician, plumber...

    staff: Mapped[Staff] = relationship(back_populates="roles")


class Guardian(Base, Stamped):
    __tablename__ = "guardian"
    __table_args__ = (CheckConstraint("preferred_language IN ('en','or','hi')", name="language"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120))
    relation: Mapped[str] = mapped_column(String(20))
    mobile: Mapped[str] = mapped_column(String(15))
    email: Mapped[str | None] = mapped_column(String(120))
    preferred_language: Mapped[str] = mapped_column(String(2), default="or")
    verified: Mapped[bool] = mapped_column(Boolean, default=False)


class StudentGuardian(Base, Stamped):
    """A guardian can have several wards, and a student can have several guardians."""

    __tablename__ = "student_guardian"
    __table_args__ = (
        Index("uq_student_guardian_primary", "student_id", unique=True,
              postgresql_where=text("is_primary")),
    )  # fmt: skip

    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), primary_key=True)
    guardian_id: Mapped[int] = mapped_column(ForeignKey("guardian.id"), primary_key=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    can_approve_gate_pass: Mapped[bool] = mapped_column(Boolean, default=False)
    may_be_contacted: Mapped[bool] = mapped_column(Boolean, default=True)

    student: Mapped[Student] = relationship(back_populates="guardian_links")
    guardian: Mapped[Guardian] = relationship()
