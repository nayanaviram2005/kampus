"""A warden (or admin) acting for a student who cannot use the app: no smartphone, a broken
screen, or standing at the warden's desk. The request belongs to the student; the audit trail
names the staff member who filed it."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.requests import NotAllowed
from app.models import Bed, BedAllotment, Block, Room, Student
from app.security.principal import Principal


def student_principal(session: Session, staff: Principal, registration_no: str) -> Principal:
    """The student as a principal, if this staff member may file for them. Anything else looks
    exactly like "no such student" so the lookup cannot be used to probe who lives where."""
    if staff.kind != "staff":
        raise NotAllowed("not found")
    student = session.scalar(
        select(Student).where(Student.registration_no == (registration_no or "").strip())
    )
    if student is None:
        raise NotAllowed("not found")
    if not staff.has_role("admin", "super_admin"):
        hostel_id = session.scalar(
            select(Block.hostel_id)
            .select_from(BedAllotment)
            .join(Bed, Bed.id == BedAllotment.bed_id)
            .join(Room, Room.id == Bed.room_id)
            .join(Block, Block.id == Room.block_id)
            .where(BedAllotment.student_id == student.id, BedAllotment.to_date.is_(None))
        )
        if hostel_id is None or not any(
            s.role == "warden" and s.hostel_id == hostel_id for s in staff.scopes
        ):
            raise NotAllowed("not found")
    return Principal("student", student.id, student.registration_no)
