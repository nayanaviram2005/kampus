"""Demo logins for development only: one account per role, one shared well-known password."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Bed, BedAllotment, Block, Room, Staff, StaffRole, Student
from app.services.auth import create_credential

DEMO_PASSWORD = "demo-pass-2026"  # noqa: S105  (synthetic data, dev only, refused elsewhere)


def seed_demo_accounts(session: Session) -> list[tuple[str, str]]:
    """Returns (label, login ID) pairs. Refuses to run outside the dev environment."""
    if settings.app_env != "dev":
        raise RuntimeError("demo accounts are for the dev environment only")

    picks: list[tuple[str, Student | Staff]] = []
    hosteller = session.scalars(
        select(Student)
        .join(BedAllotment, BedAllotment.student_id == Student.id)
        .where(BedAllotment.to_date.is_(None))
        .order_by(Student.registration_no)
        .limit(1)
    ).first()
    day_scholar = session.scalars(
        select(Student).where(Student.residence_type == "day_scholar")
        .order_by(Student.registration_no).limit(1)
    ).first()  # fmt: skip
    picks += [("student (hosteller)", hosteller), ("student (day scholar)", day_scholar)]
    if hosteller and hosteller.proctor:
        picks.append(("proctor", hosteller.proctor))

    # The warden of the hosteller's own hostel, so the demo shows the object-level rule working.
    if hosteller:
        hostel_id = session.scalar(
            select(Block.hostel_id)
            .join(Room, Room.block_id == Block.id)
            .join(Bed, Bed.room_id == Room.id)
            .join(BedAllotment, BedAllotment.bed_id == Bed.id)
            .where(BedAllotment.student_id == hosteller.id, BedAllotment.to_date.is_(None))
        )
        warden = session.scalars(
            select(Staff).join(StaffRole)
            .where(StaffRole.role == "warden", StaffRole.hostel_id == hostel_id)
            .order_by(Staff.id).limit(1)
        ).first()  # fmt: skip
        if warden:
            picks.append(("warden", warden))

    electrician = session.scalars(
        select(Staff).join(StaffRole)
        .where(StaffRole.role == "technician", StaffRole.trade == "electrician")
        .order_by(Staff.id).limit(1)
    ).first()  # fmt: skip
    if electrician:
        picks.append(("technician (electrician)", electrician))

    for role in (
        "hod",
        "clerk",
        "accounts",
        "guard",
        "admin",
        "super_admin",
        "principal",
        "vice_principal",
        "grievance",
    ):
        staff = session.scalars(
            select(Staff).join(StaffRole).where(StaffRole.role == role).order_by(Staff.id).limit(1)
        ).first()
        if staff:
            picks.append((role, staff))

    out = []
    for label, person in picks:
        if person is None:
            continue
        is_student = isinstance(person, Student)
        create_credential(
            session,
            student=person if is_student else None,
            staff=None if is_student else person,
            password=DEMO_PASSWORD,
            must_change=False,
        )
        out.append((label, person.registration_no if is_student else person.staff_code))
    return out
