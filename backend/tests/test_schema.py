from datetime import date, time

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import (
    Bed,
    BedAllotment,
    Block,
    Branch,
    Department,
    Guardian,
    Hostel,
    Room,
    Staff,
    StaffRole,
    Student,
    StudentGuardian,
)  # fmt: skip


def _branch(db):
    dept = Department(code="CSE", name="Computer Science")
    branch = Branch(code="CSE", name="Computer Science", department=dept)
    db.add(branch)
    db.flush()
    return branch


def _student(db, branch, regno="2301289262", email=None):
    s = Student(
        registration_no=regno, full_name="Test Student", date_of_birth=date(2005, 1, 1),
        gender="M", mobile="5000000000", college_email=email or f"{regno}@students.example",
        first_admission_date=date(2023, 8, 1), branch=branch, residence_type="hosteller",
        permanent_address="somewhere",
    )  # fmt: skip
    db.add(s)
    db.flush()
    return s


def _bed(db):
    hostel = Hostel(name="H", gender_scope="M", curfew_time=time(22, 0))
    block = Block(hostel=hostel, name="A", floors=1)
    room = Room(block=block, floor=1, number="101", capacity=3)
    bed = Bed(room=room, label="A")
    db.add(bed)
    db.flush()
    return bed


@pytest.mark.parametrize("bad", ["230128926", "230128926X", "2301-28926"])
def test_registration_number_format_is_enforced_by_the_database(db, bad):
    with pytest.raises(IntegrityError):
        _student(db, _branch(db), regno=bad)


def test_registration_number_is_unique(db):
    branch = _branch(db)
    _student(db, branch)
    with pytest.raises(IntegrityError):
        _student(db, branch, email="other@students.example")


def test_two_students_cannot_hold_the_same_bed_at_once(db):
    branch, bed = _branch(db), _bed(db)
    a, b = _student(db, branch), _student(db, branch, regno="2301289263")
    db.add(BedAllotment(student=a, bed=bed, from_date=date(2023, 8, 5)))
    db.flush()
    db.add(BedAllotment(student=b, bed=bed, from_date=date(2023, 8, 6)))
    with pytest.raises(IntegrityError):
        db.flush()


def test_a_bed_can_be_reused_after_the_first_occupant_leaves(db):
    branch, bed = _branch(db), _bed(db)
    a, b = _student(db, branch), _student(db, branch, regno="2301289263")
    db.add(BedAllotment(student=a, bed=bed, from_date=date(2023, 8, 5), to_date=date(2024, 6, 1)))
    db.add(BedAllotment(student=b, bed=bed, from_date=date(2024, 8, 1)))
    db.flush()


def test_a_student_cannot_hold_two_beds_at_once(db):
    branch, bed = _branch(db), _bed(db)
    other = Bed(room=bed.room, label="B")
    db.add(other)
    s = _student(db, branch)
    db.add(BedAllotment(student=s, bed=bed, from_date=date(2023, 8, 5)))
    db.flush()
    db.add(BedAllotment(student=s, bed=other, from_date=date(2023, 8, 6)))
    with pytest.raises(IntegrityError):
        db.flush()


def test_a_student_has_at_most_one_primary_guardian(db):
    s = _student(db, _branch(db))
    g1 = Guardian(full_name="A", relation="father", mobile="5000000001")
    g2 = Guardian(full_name="B", relation="mother", mobile="5000000002")
    s.guardian_links.append(StudentGuardian(guardian=g1, is_primary=True))
    db.flush()
    s.guardian_links.append(StudentGuardian(guardian=g2, is_primary=True))
    with pytest.raises(IntegrityError):
        db.flush()


def test_one_guardian_can_have_several_wards(db):
    branch = _branch(db)
    g = Guardian(full_name="A", relation="father", mobile="5000000001")
    wards = [_student(db, branch, regno=r) for r in ("2301289262", "2501289011")]
    for ward in wards:
        ward.guardian_links.append(StudentGuardian(guardian=g))
    db.flush()


def test_duplicate_role_with_the_same_scope_is_rejected_even_with_nulls(db):
    s = Staff(
        staff_code="TAT-CLK-0001", staff_kind="non_teaching", full_name="C", gender="F",
        date_of_birth=date(1990, 1, 1), mobile="5000000003", email="c@tat.example",
        designation="Office Clerk", joining_date=date(2015, 1, 1),
    )  # fmt: skip
    s.roles += [StaffRole(role="clerk"), StaffRole(role="clerk")]
    db.add(s)
    with pytest.raises(IntegrityError):
        db.flush()


def test_unknown_role_is_rejected(db):
    s = Staff(
        staff_code="TAT-CLK-0002", staff_kind="non_teaching", full_name="C", gender="F",
        date_of_birth=date(1990, 1, 1), mobile="5000000003", email="d@tat.example",
        designation="Office Clerk", joining_date=date(2015, 1, 1),
    )  # fmt: skip
    s.roles.append(StaffRole(role="emperor"))
    db.add(s)
    with pytest.raises(IntegrityError):
        db.flush()
