"""Tables for the working sections: hostel room changes, venues, stores, health, alumni,
course feedback and parent links."""

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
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


class RoomChange(Base, Stamped):
    """A hostel student asks to move to a free bed, or to swap with a named roommate."""

    __tablename__ = "room_change"
    __table_args__ = (
        CheckConstraint("status IN ('submitted','approved','rejected','cancelled')", name="status"),
        CheckConstraint("kind IN ('move','swap')", name="kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(20), unique=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    kind: Mapped[str] = mapped_column(String(6))
    wanted_bed_id: Mapped[int | None] = mapped_column(ForeignKey("bed.id"))
    swap_with_student_id: Mapped[int | None] = mapped_column(ForeignKey("student.id"))
    swap_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(10), default="submitted", index=True)
    decided_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    decision_note: Mapped[str | None] = mapped_column(String(300))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Venue(Base, Stamped):
    __tablename__ = "venue"
    __table_args__ = (CheckConstraint("capacity >= 1", name="capacity"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    kind: Mapped[str] = mapped_column(String(20), default="hall")  # hall, lab, ground, vehicle ...
    capacity: Mapped[int] = mapped_column(Integer, default=30)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class VenueBooking(Base, Stamped):
    """A request to use a venue for a window of time. Approved bookings never overlap."""

    __tablename__ = "venue_booking"
    __table_args__ = (
        CheckConstraint("status IN ('requested','approved','rejected','cancelled')", name="status"),
        CheckConstraint("ends_at > starts_at", name="window"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(20), unique=True)
    venue_id: Mapped[int] = mapped_column(ForeignKey("venue.id"), index=True)
    student_id: Mapped[int | None] = mapped_column(ForeignKey("student.id"))
    staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    club_id: Mapped[int | None] = mapped_column(ForeignKey("club.id"))
    purpose: Mapped[str] = mapped_column(String(200))
    attendees: Mapped[int] = mapped_column(Integer, default=1)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(10), default="requested", index=True)
    decided_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    decision_note: Mapped[str | None] = mapped_column(String(300))


class StockItem(Base, Stamped):
    __tablename__ = "stock_item"
    __table_args__ = (CheckConstraint("quantity >= 0", name="quantity"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    unit: Mapped[str] = mapped_column(String(12), default="pcs")
    quantity: Mapped[int] = mapped_column(Integer, default=0)
    reorder_level: Mapped[int] = mapped_column(Integer, default=0)
    location: Mapped[str | None] = mapped_column(String(80))


class StockMovement(Base):
    """Every change to a stock quantity, with who made it and why. Never edited."""

    __tablename__ = "stock_movement"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("stock_item.id"), index=True)
    change: Mapped[int] = mapped_column(Integer)
    balance: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(160))
    by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    for_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class HealthSlot(Base, Stamped):
    """One bookable appointment at the health centre or counselling."""

    __tablename__ = "health_slot"
    __table_args__ = (
        UniqueConstraint("kind", "starts_at"),
        CheckConstraint("kind IN ('health','counselling')", name="kind"),
        CheckConstraint("status IN ('open','booked','done','cancelled','no_show')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(12))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    minutes: Mapped[int] = mapped_column(Integer, default=15)
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)
    student_id: Mapped[int | None] = mapped_column(ForeignKey("student.id"), index=True)
    staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"), index=True)
    concern: Mapped[str | None] = mapped_column(String(300))
    note: Mapped[str | None] = mapped_column(Text)  # the clinician's note: only clinicians read it
    rest_days: Mapped[int] = mapped_column(Integer, default=0)
    seen_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))


class AlumniRecord(Base, Stamped):
    __tablename__ = "alumni_record"

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120))
    grad_year: Mapped[int] = mapped_column(Integer, index=True)
    branch_code: Mapped[str] = mapped_column(String(10), index=True)
    company: Mapped[str | None] = mapped_column(String(120))
    role: Mapped[str | None] = mapped_column(String(120))
    city: Mapped[str | None] = mapped_column(String(80))
    email: Mapped[str | None] = mapped_column(String(160))
    mentor: Mapped[bool] = mapped_column(Boolean, default=False)
    topics: Mapped[list] = mapped_column(JSONB, default=list)


class FeedbackRound(Base, Stamped):
    """Anonymous end-of-term feedback on the courses a section studies."""

    __tablename__ = "feedback_round"
    __table_args__ = (UniqueConstraint("term", "section_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    term: Mapped[str] = mapped_column(String(10))
    section_id: Mapped[int] = mapped_column(ForeignKey("section.id"), index=True)
    closes_on: Mapped[date] = mapped_column(Date)


class FeedbackSubmission(Base):
    """Remembers THAT a student answered (so they answer once), never WHAT they answered."""

    __tablename__ = "feedback_submission"

    round_id: Mapped[int] = mapped_column(ForeignKey("feedback_round.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), primary_key=True)


class FeedbackAnswer(Base):
    """One rating of one teaching. Not linked to any student."""

    __tablename__ = "feedback_answer"
    __table_args__ = (CheckConstraint("rating BETWEEN 1 AND 5", name="rating"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(ForeignKey("feedback_round.id"), index=True)
    teaching_id: Mapped[int] = mapped_column(ForeignKey("teaching.id"), index=True)
    rating: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(String(300))


class ParentLink(Base, Stamped):
    """A read-only window a student opens for a parent. Revocable, expires."""

    __tablename__ = "parent_link"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    secret_hash: Mapped[str] = mapped_column(String(64), unique=True)
    label: Mapped[str] = mapped_column(String(60), default="Parent")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExamSeat(Base):
    """Where one student sits for one paper."""

    __tablename__ = "exam_seat"
    __table_args__ = (UniqueConstraint("paper_id", "room", "seat_no"),)

    paper_id: Mapped[int] = mapped_column(ForeignKey("exam_paper.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), primary_key=True, index=True)
    room: Mapped[str] = mapped_column(String(40))
    seat_no: Mapped[int] = mapped_column(Integer)


class InvigilationDuty(Base):
    __tablename__ = "invigilation_duty"
    __table_args__ = (UniqueConstraint("paper_id", "room", "staff_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    paper_id: Mapped[int] = mapped_column(ForeignKey("exam_paper.id"), index=True)
    room: Mapped[str] = mapped_column(String(40))
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"), index=True)


class ElectiveOffering(Base, Stamped):
    """An optional subject a branch may take this term, with a limited number of seats."""

    __tablename__ = "elective_offering"
    __table_args__ = (
        UniqueConstraint("subject_id", "term"),
        CheckConstraint("seats >= 1", name="seats"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subject.id"))
    term: Mapped[str] = mapped_column(String(10))
    group_name: Mapped[str] = mapped_column(String(60))  # a student takes one per group
    seats: Mapped[int] = mapped_column(Integer)
    closes_on: Mapped[date] = mapped_column(Date)


class ElectiveChoice(Base, Stamped):
    __tablename__ = "elective_choice"
    __table_args__ = (CheckConstraint("status IN ('enrolled','dropped')", name="status"),)

    offering_id: Mapped[int] = mapped_column(ForeignKey("elective_offering.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), primary_key=True, index=True)
    status: Mapped[str] = mapped_column(String(8), default="enrolled")


class Publication(Base, Stamped):
    __tablename__ = "publication"
    __table_args__ = (
        CheckConstraint("kind IN ('journal','conference','patent','book','other')", name="kind"),
        CheckConstraint("status IN ('submitted','verified','rejected')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(300))
    venue: Mapped[str] = mapped_column(String(200))
    year: Mapped[int] = mapped_column(Integer, index=True)
    link: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(10), default="submitted", index=True)
    verified_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    note: Mapped[str | None] = mapped_column(String(300))


class PlacementRound(Base, Stamped):
    __tablename__ = "placement_round"
    __table_args__ = (UniqueConstraint("opportunity_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    opportunity_id: Mapped[int] = mapped_column(ForeignKey("opportunity.id"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(60))
    day: Mapped[date | None] = mapped_column(Date)
    venue: Mapped[str | None] = mapped_column(String(80))


class RoundResult(Base):
    __tablename__ = "round_result"
    __table_args__ = (CheckConstraint("outcome IN ('cleared','eliminated')", name="outcome"),)

    round_id: Mapped[int] = mapped_column(ForeignKey("placement_round.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), primary_key=True, index=True)
    outcome: Mapped[str] = mapped_column(String(10))


class ActivityProgram(Base, Stamped):
    """NSS, NCC, a sports squad, a cultural group: students enrol and staff log hours."""

    __tablename__ = "activity_program"
    __table_args__ = (
        CheckConstraint("kind IN ('nss','ncc','sports','cultural','other')", name="kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    kind: Mapped[str] = mapped_column(String(10))
    description: Mapped[str] = mapped_column(Text, default="")
    seats: Mapped[int | None] = mapped_column(Integer)
    hours_needed: Mapped[int | None] = mapped_column(Integer)  # for a completion certificate
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class ActivityEnrolment(Base, Stamped):
    __tablename__ = "activity_enrolment"
    __table_args__ = (CheckConstraint("status IN ('enrolled','withdrawn')", name="status"),)

    program_id: Mapped[int] = mapped_column(ForeignKey("activity_program.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), primary_key=True, index=True)
    status: Mapped[str] = mapped_column(String(10), default="enrolled")


class ActivityHours(Base):
    """One entry of hours worked. Entries are only added, so the total can be audited."""

    __tablename__ = "activity_hours"
    __table_args__ = (CheckConstraint("hours BETWEEN 1 AND 12", name="hours"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("activity_program.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    day: Mapped[date] = mapped_column(Date)
    hours: Mapped[int] = mapped_column(Integer)
    what: Mapped[str] = mapped_column(String(160))
    logged_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))


class SyllabusUnit(Base, Stamped):
    __tablename__ = "syllabus_unit"
    __table_args__ = (UniqueConstraint("subject_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subject.id"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(160))
    topics: Mapped[str] = mapped_column(Text, default="")
    hours: Mapped[int] = mapped_column(Integer, default=0)


class CourseOutcome(Base, Stamped):
    __tablename__ = "course_outcome"
    __table_args__ = (UniqueConstraint("subject_id", "code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subject.id"), index=True)
    code: Mapped[str] = mapped_column(String(8))  # CO1, CO2 ...
    text: Mapped[str] = mapped_column(String(300))


class Appraisal(Base, Stamped):
    """A yearly self-appraisal by staff, reviewed by someone senior."""

    __tablename__ = "appraisal"
    __table_args__ = (
        UniqueConstraint("staff_id", "year"),
        CheckConstraint("status IN ('draft','submitted','reviewed')", name="status"),
        CheckConstraint("rating IS NULL OR rating BETWEEN 1 AND 5", name="rating"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"), index=True)
    year: Mapped[int] = mapped_column(Integer)
    achievements: Mapped[str] = mapped_column(Text, default="")
    goals: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="draft")
    reviewer_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    rating: Mapped[int | None] = mapped_column(Integer)
    remark: Mapped[str | None] = mapped_column(String(500))


class Enquiry(Base, Stamped):
    """A question from someone outside the college (admissions, visits). No login needed."""

    __tablename__ = "enquiry"
    __table_args__ = (CheckConstraint("status IN ('new','answered')", name="status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(16), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    contact: Mapped[str] = mapped_column(String(120))  # phone or email
    topic: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(10), default="new", index=True)
    answer: Mapped[str | None] = mapped_column(String(1000))
    answered_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))


class ServiceEntry(Base, Stamped):
    """One line in a staff member's service book (joining, promotion, award...). Append-only."""

    __tablename__ = "service_entry"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('joining','promotion','posting','training','award','increment','other')",
            name="kind",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"), index=True)
    kind: Mapped[str] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(String(140))
    on_date: Mapped[date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(400))
    added_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))


class Convocation(Base, Stamped):
    """A degree ceremony students register for before a closing date."""

    __tablename__ = "convocation"
    __table_args__ = (CheckConstraint("max_guests BETWEEN 0 AND 5", name="guests"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    held_on: Mapped[date] = mapped_column(Date)
    registration_closes: Mapped[date] = mapped_column(Date)
    venue: Mapped[str] = mapped_column(String(120))
    max_guests: Mapped[int] = mapped_column(Integer, default=2)
    created_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))


class ConvocationReg(Base, Stamped):
    __tablename__ = "convocation_reg"
    __table_args__ = (
        UniqueConstraint("convocation_id", "student_id"),
        CheckConstraint("status IN ('registered','withdrawn','attended')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    convocation_id: Mapped[int] = mapped_column(ForeignKey("convocation.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    guests: Mapped[int] = mapped_column(Integer, default=0)
    gown_size: Mapped[str | None] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(10), default="registered")


class Payslip(Base, Stamped):
    """One month's pay record for a staff member. Amounts are whole rupees; entered by HR."""

    __tablename__ = "payslip"
    __table_args__ = (
        UniqueConstraint("staff_id", "month"),
        CheckConstraint("gross >= 0 AND net >= 0", name="amounts"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"), index=True)
    month: Mapped[str] = mapped_column(String(7))  # YYYY-MM
    gross: Mapped[int] = mapped_column(Integer)
    deductions: Mapped[dict] = mapped_column(JSONB, default=dict)
    net: Mapped[int] = mapped_column(Integer)
    entered_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))


class CounsellingNote(Base, Stamped):
    """A private counsellor note with an optional follow-up date. Only counsellors read it."""

    __tablename__ = "counselling_note"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    note: Mapped[str] = mapped_column(String(1000))
    follow_up_on: Mapped[date | None] = mapped_column(Date, index=True)
    done: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class Project(Base, Stamped):
    """A student project or thesis: proposed, approved by the guide, reported on, evaluated."""

    __tablename__ = "project"
    __table_args__ = (
        CheckConstraint(
            "status IN ('proposed','approved','rejected','submitted','evaluated','withdrawn')",
            name="status",
        ),
        CheckConstraint("marks IS NULL OR marks BETWEEN 0 AND 100", name="marks"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    guide_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"), index=True)
    title: Mapped[str] = mapped_column(String(140))
    abstract: Mapped[str] = mapped_column(String(1200))
    status: Mapped[str] = mapped_column(String(10), default="proposed", index=True)
    report_link: Mapped[str | None] = mapped_column(String(300))
    marks: Mapped[int | None] = mapped_column(Integer)
    decision_note: Mapped[str | None] = mapped_column(String(400))


class ProjectUpdate(Base, Stamped):
    """A progress line from the student or a comment from the guide. Append-only."""

    __tablename__ = "project_update"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("project.id"), index=True)
    by_kind: Mapped[str] = mapped_column(String(7))
    text: Mapped[str] = mapped_column(String(600))


class SupportPlan(Base, Stamped):
    """Support a student is owed (scribe, extra time...). The private note is welfare-only."""

    __tablename__ = "support_plan"
    __table_args__ = (UniqueConstraint("student_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    needs: Mapped[list] = mapped_column(JSONB, default=list)
    valid_until: Mapped[date] = mapped_column(Date)
    private_note: Mapped[str | None] = mapped_column(String(500))
    set_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))


class LabSlot(Base, Stamped):
    """A practical session a teacher opens in a lab; students sign up until it fills."""

    __tablename__ = "lab_slot"
    __table_args__ = (
        CheckConstraint("capacity BETWEEN 1 AND 120", name="capacity"),
        CheckConstraint("status IN ('open','cancelled')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("staff.id"), index=True)
    lab: Mapped[str] = mapped_column(String(80), index=True)
    title: Mapped[str] = mapped_column(String(120))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    capacity: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="open")


class LabSignup(Base, Stamped):
    __tablename__ = "lab_signup"
    __table_args__ = (UniqueConstraint("slot_id", "student_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    slot_id: Mapped[int] = mapped_column(ForeignKey("lab_slot.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    attended: Mapped[bool | None] = mapped_column(Boolean)


class Applicant(Base, Stamped):
    """Someone applying to join a branch; moves through the admissions stages. No login to apply."""

    __tablename__ = "applicant"
    __table_args__ = (
        CheckConstraint(
            "status IN ('applied','docs_ok','waitlisted','offered',"
            "'admitted','rejected','withdrawn')",
            name="status",
        ),
        CheckConstraint("entrance_rank BETWEEN 1 AND 2000000", name="rank"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(16), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    contact: Mapped[str] = mapped_column(String(120))
    branch_id: Mapped[int] = mapped_column(ForeignKey("branch.id"), index=True)
    entrance_rank: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10), default="applied", index=True)
    note: Mapped[str | None] = mapped_column(String(300))
    decided_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))



class Incident(Base, Stamped):
    """A security incident logged at the gate or a hostel. Staff-only; students never see these."""

    __tablename__ = "incident"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('theft','fight','fire','vehicle','trespass','medical','damage','other')",
            name="kind",
        ),
        CheckConstraint("severity IN ('low','medium','high')", name="severity"),
        CheckConstraint("status IN ('open','closed')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(16), unique=True)
    kind: Mapped[str] = mapped_column(String(10))
    severity: Mapped[str] = mapped_column(String(6))
    place: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(String(800))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    student_id: Mapped[int | None] = mapped_column(ForeignKey("student.id"))
    status: Mapped[str] = mapped_column(String(6), default="open", index=True)
    closing_note: Mapped[str | None] = mapped_column(String(400))
    logged_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    closed_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))


class MaintenanceTask(Base, Stamped):
    """A recurring upkeep job (fire extinguishers, tanks, lifts) and the next date it is due."""

    __tablename__ = "maintenance_task"
    __table_args__ = (CheckConstraint("interval_days BETWEEN 7 AND 730", name="interval"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    location: Mapped[str] = mapped_column(String(100))
    interval_days: Mapped[int] = mapped_column(Integer)
    next_due: Mapped[date] = mapped_column(Date, index=True)
    last_done: Mapped[date | None] = mapped_column(Date)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))


class MaintenanceLog(Base, Stamped):
    __tablename__ = "maintenance_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("maintenance_task.id"), index=True)
    done_on: Mapped[date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(300))
    done_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))


class PlacementOffer(Base, Stamped):
    """A job offer made to a selected student: the package the college reports on."""

    __tablename__ = "placement_offer"
    __table_args__ = (
        UniqueConstraint("opportunity_id", "student_id"),
        CheckConstraint("status IN ('offered','accepted','declined')", name="status"),
        CheckConstraint("ctc BETWEEN 100000 AND 100000000", name="ctc"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    opportunity_id: Mapped[int] = mapped_column(ForeignKey("opportunity.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    role: Mapped[str] = mapped_column(String(100))
    ctc: Mapped[int] = mapped_column(Integer)  # whole rupees a year
    status: Mapped[str] = mapped_column(String(8), default="offered")
    recorded_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))


class PlacementProfile(Base, Stamped):
    """What a student shows recruiters: skills, links, a short summary. One per student."""

    __tablename__ = "placement_profile"
    __table_args__ = (UniqueConstraint("student_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    skills: Mapped[list] = mapped_column(JSONB, default=list)
    summary: Mapped[str | None] = mapped_column(String(500))
    resume_link: Mapped[str | None] = mapped_column(String(300))
    github: Mapped[str | None] = mapped_column(String(200))
    linkedin: Mapped[str | None] = mapped_column(String(200))


class Substitution(Base, Stamped):
    """Someone covers one period of a class on one date, usually because the teacher is away."""

    __tablename__ = "substitution"
    __table_args__ = (UniqueConstraint("teaching_id", "on_date", "period"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    teaching_id: Mapped[int] = mapped_column(ForeignKey("teaching.id"), index=True)
    on_date: Mapped[date] = mapped_column(Date, index=True)
    period: Mapped[int] = mapped_column(Integer)
    substitute_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"), index=True)
    assigned_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))


class Delegation(Base, Stamped):
    """A role lent to a colleague for a few days (leave, travel). Copies the scope of one of the
    lender's own role rows, never passes on, and ends on its own."""

    __tablename__ = "delegation"
    __table_args__ = (CheckConstraint("ends_on >= starts_on", name="window"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    from_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"), index=True)
    to_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"), index=True)
    source_role_id: Mapped[int] = mapped_column(ForeignKey("staff_role.id"))
    role: Mapped[str] = mapped_column(String(14))
    hostel_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)
    gate_id: Mapped[int | None] = mapped_column(Integer)
    mess_id: Mapped[int | None] = mapped_column(Integer)
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date, index=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))


class ReadingRoom(Base, Stamped):
    """A library reading room with a fixed number of seats."""

    __tablename__ = "reading_room"
    __table_args__ = (CheckConstraint("seats BETWEEN 1 AND 500", name="seats"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    seats: Mapped[int] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")


class SeatBooking(Base, Stamped):
    """A student's seat in a reading room for a time window."""

    __tablename__ = "seat_booking"
    __table_args__ = (CheckConstraint("ends_at > starts_at", name="window"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("reading_room.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    cancelled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class LocalGuardian(Base, Stamped):
    """The person in town the college calls in an emergency, kept by the student themself."""

    __tablename__ = "local_guardian"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), unique=True)
    full_name: Mapped[str] = mapped_column(String(120))
    mobile: Mapped[str] = mapped_column(String(15))
    relation: Mapped[str] = mapped_column(String(30))
    address: Mapped[str] = mapped_column(String(300))


class DisciplinaryAction(Base, Stamped):
    """A disciplinary action on a student's record. Private to the people who decide and appeal."""

    __tablename__ = "disciplinary_action"
    __table_args__ = (
        CheckConstraint("kind IN ('warning','fine','suspension','other')", name="kind"),
        CheckConstraint("fine_amount >= 0", name="fine"),
        CheckConstraint("status IN ('active','appealed','revoked','closed')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    kind: Mapped[str] = mapped_column(String(12))
    reason: Mapped[str] = mapped_column(String(400))
    fine_amount: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    until: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="active", server_default="active")
    recorded_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    decision_note: Mapped[str | None] = mapped_column(String(400))
    charge_id: Mapped[int | None] = mapped_column(Integer)


class Vendor(Base, Stamped):
    """A supplier or contractor the college buys from."""

    __tablename__ = "vendor"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    contact: Mapped[str] = mapped_column(String(120))
    gstin: Mapped[str | None] = mapped_column(String(15))
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")


class DepartmentBudget(Base, Stamped):
    """What a department may spend in one academic year (whole rupees)."""

    __tablename__ = "department_budget"
    __table_args__ = (
        UniqueConstraint("department_id", "academic_year"),
        CheckConstraint("amount >= 0", name="amount"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("department.id"), index=True)
    academic_year: Mapped[str] = mapped_column(String(9))
    amount: Mapped[int] = mapped_column(Integer)


class Tender(Base, Stamped):
    """A purchase or job put out for quotes."""

    __tablename__ = "tender"
    __table_args__ = (
        CheckConstraint("status IN ('open','awarded','cancelled')", name="status"),
        CheckConstraint("estimate > 0", name="estimate"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    department_id: Mapped[int] = mapped_column(ForeignKey("department.id"), index=True)
    estimate: Mapped[int] = mapped_column(Integer)
    closes_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="open", server_default="open")
    created_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    awarded_quote_id: Mapped[int | None] = mapped_column(Integer)
    award_note: Mapped[str | None] = mapped_column(String(300))


class TenderQuote(Base, Stamped):
    __tablename__ = "tender_quote"
    __table_args__ = (
        UniqueConstraint("tender_id", "vendor_id"),
        CheckConstraint("amount > 0", name="amount"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tender_id: Mapped[int] = mapped_column(ForeignKey("tender.id"), index=True)
    vendor_id: Mapped[int] = mapped_column(ForeignKey("vendor.id"))
    amount: Mapped[int] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(200))


class Expense(Base, Stamped):
    """Money spent or committed against a department's budget."""

    __tablename__ = "expense"
    __table_args__ = (CheckConstraint("amount > 0", name="amount"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("department.id"), index=True)
    academic_year: Mapped[str] = mapped_column(String(9))
    amount: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(200))
    vendor_id: Mapped[int | None] = mapped_column(ForeignKey("vendor.id"))
    tender_id: Mapped[int | None] = mapped_column(Integer)
    recorded_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))


class PurchaseOrder(Base, Stamped):
    """Made when a tender is awarded: ordered, received, then paid against a matching invoice."""

    __tablename__ = "purchase_order"
    __table_args__ = (
        CheckConstraint("status IN ('ordered','received','paid','cancelled')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    po_no: Mapped[str] = mapped_column(String(16), unique=True)
    tender_id: Mapped[int] = mapped_column(ForeignKey("tender.id"), unique=True)
    vendor_id: Mapped[int] = mapped_column(ForeignKey("vendor.id"))
    amount: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="ordered", server_default="ordered")
    received_on: Mapped[date | None] = mapped_column(Date)
    received_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    received_note: Mapped[str | None] = mapped_column(String(300))
    invoice_no: Mapped[str | None] = mapped_column(String(40))
    paid_on: Mapped[date | None] = mapped_column(Date)
    paid_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    paid_ref: Mapped[str | None] = mapped_column(String(60))
