import time
from datetime import date

import pytest
from sqlalchemy import func, select

from app.ids.errors import InvalidIdError
from app.ids.student import parse_registration_no
from app.ids.teacher import parse_teacher_id
from app.models import BedAllotment, Staff, StaffRole, Student, StudentGuardian
from app.seed.generate import seed_database
from app.services.profile import get_staff_profile, get_student_profile
from app.services.reference import load_reference

TODAY = date(2026, 12, 6)


@pytest.fixture
def seeded(db):
    started = time.perf_counter()
    counts = seed_database(db, today=TODAY)
    db.flush()
    return db, counts, time.perf_counter() - started


def test_seed_is_fast_and_the_right_size(seeded):
    _, counts, elapsed = seeded
    assert elapsed < 60
    assert 1900 <= counts["students"] <= 2100
    assert 120 <= counts["staff"] <= 200
    assert counts["hostels"] == 5
    assert counts["beds"] == counts["rooms"] * 3


def test_every_registration_number_parses_cleanly(seeded):
    db, *_ = seeded
    ref = load_reference(db)
    for (regno,) in db.execute(select(Student.registration_no)):
        sid = parse_registration_no(regno, programmes=ref.programmes, colleges=ref.colleges)
        assert sid.warnings == (), (regno, sid.warnings)


def test_teacher_ids_resolve_and_the_unusual_ones_are_present(seeded):
    db, *_ = seeded
    ref = load_reference(db)
    layouts, transferred = set(), 0
    for (code,) in db.execute(select(Staff.staff_code).where(Staff.staff_kind == "teacher")):
        t = parse_teacher_id(code, disciplines=ref.disciplines, colleges=ref.colleges)
        assert not t.needs_confirmation, code
        layouts.add(t.layout)
        transferred += bool(t.transferred_in)
    assert layouts == {"standard", "variant_2017"}
    assert transferred == 2


def test_hostel_allocation_is_consistent(seeded):
    db, *_ = seeded
    hostellers = db.scalar(
        select(func.count()).select_from(Student).where(Student.residence_type == "hosteller")
    )
    current = db.scalar(
        select(func.count()).select_from(BedAllotment).where(BedAllotment.to_date.is_(None))
    )
    assert hostellers == current > 0
    no_mess = db.scalar(
        select(func.count()).select_from(Student)
        .where(Student.residence_type == "hosteller", Student.mess_id.is_(None))
    )  # fmt: skip
    assert no_mess == 0


def test_every_student_has_a_primary_guardian_and_a_proctor(seeded):
    db, *_ = seeded
    without_proctor = db.scalar(
        select(func.count()).select_from(Student).where(Student.proctor_id.is_(None))
    )
    without_primary = db.scalar(
        select(func.count()).select_from(Student)
        .where(~Student.guardian_links.any(StudentGuardian.is_primary))
    )  # fmt: skip
    assert without_proctor == 0
    assert without_primary == 0


def test_seed_is_reproducible(db):
    def snapshot():
        seed_database(db, today=TODAY, scale=0.1)
        return db.execute(
            select(Student.registration_no, Student.full_name, Student.mobile)
            .order_by(Student.registration_no)
        ).all()  # fmt: skip

    first = snapshot()
    db.rollback()  # undo the first run, keep the schema
    second = snapshot()
    assert first and first == second


def test_one_key_returns_the_whole_linked_profile(seeded):
    db, *_ = seeded
    profile = get_student_profile(db, "2301289001", on=TODAY)
    assert profile["registration_no"] == "2301289001"
    d = profile["derived"]
    assert (d["admission_year"], d["programme"], d["entry_type"]) == (2023, "B.Tech", "regular")
    assert d["college"] == "Trident Academy of Technology"
    assert (d["batch"], d["year_of_study"], d["semester"]) == ("2023-27", 4, 7)
    assert profile["academic"]["branch"]
    assert profile["academic"]["proctor"]["staff_code"]
    assert profile["guardians"] and profile["guardians"][0]["primary"]
    assert "outstanding_inr" in profile["finance"]
    assert profile["residence"]["type"] in ("hosteller", "day_scholar")


def test_a_hosteller_profile_includes_bed_and_hostel(seeded):
    db, *_ = seeded
    regno = db.scalar(
        select(Student.registration_no).where(Student.residence_type == "hosteller").limit(1)
    )
    res = get_student_profile(db, regno, on=TODAY)["residence"]
    assert {"hostel", "block", "room", "bed", "mess"} <= res.keys()


def test_lateral_entry_student_profile(seeded):
    db, *_ = seeded
    profile = get_student_profile(db, "2421289001", on=TODAY)
    assert profile["derived"]["entry_type"] == "lateral"
    assert profile["derived"]["batch"] == "2024-27"
    assert profile["derived"]["year_of_study"] == 4


def test_unknown_student_returns_none_and_bad_input_raises(seeded):
    db, *_ = seeded
    assert get_student_profile(db, "2301289999", on=TODAY) is None
    with pytest.raises(InvalidIdError):
        get_student_profile(db, "not-an-id")


def test_staff_profile_decodes_the_teacher_id_and_lists_roles(seeded):
    db, *_ = seeded
    code = db.scalar(select(Staff.staff_code).where(Staff.staff_kind == "teacher").limit(1))
    p = get_staff_profile(db, code.lower())
    assert p["kind"] == "teacher"
    assert p["from_id"]["id_issue_year"] >= 2008
    assert any(r["role"] == "faculty" for r in p["roles"])
    assert get_staff_profile(db, "TAT-ZZZ-0000") is None


def test_one_person_can_hold_two_roles(seeded):
    db, *_ = seeded
    both = db.scalars(
        select(Staff.staff_code).where(
            Staff.roles.any(StaffRole.role == "faculty"),
            Staff.roles.any(StaffRole.role == "warden"),
        )
    ).all()
    assert len(both) == 1
    roles = {r["role"] for r in get_staff_profile(db, both[0])["roles"]}
    assert {"faculty", "warden"} <= roles


def test_non_teaching_staff_profile_has_no_decoded_id(seeded):
    db, *_ = seeded
    p = get_staff_profile(db, "TAT-GRD-0001")
    assert p["kind"] == "non_teaching"
    assert p["from_id"] is None
    assert p["roles"][0]["role"] == "guard"
