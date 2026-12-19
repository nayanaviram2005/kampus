from datetime import date

import pytest

from app.ids.academic import AcademicCalendar, academic_year_start, position_on
from app.ids.student import parse_registration_no


def test_reference_student_today_is_year_4_semester_7():
    pos = parse_registration_no("2301289262").position_on(date(2026, 12, 6))
    assert (pos.year_of_study, pos.semester, pos.status) == (4, 7, "active")


@pytest.mark.parametrize(
    ("on", "year", "sem"),
    [
        (date(2023, 7, 1), 1, 1),
        (date(2023, 12, 31), 1, 1),
        (date(2024, 1, 1), 1, 2),
        (date(2024, 6, 30), 1, 2),
        (date(2024, 7, 1), 2, 3),
        (date(2027, 1, 15), 4, 8),
    ],
)
def test_regular_btech_semesters(on, year, sem):
    pos = parse_registration_no("2301289262").position_on(on)
    assert (pos.year_of_study, pos.semester, pos.status) == (year, sem, "active")


def test_lateral_entry_starts_in_year_2_semester_3():
    pos = parse_registration_no("2321289005").position_on(date(2023, 8, 1))
    assert (pos.year_of_study, pos.semester, pos.status) == (2, 3, "active")


def test_before_admission_is_not_started():
    pos = parse_registration_no("2301289262").position_on(date(2023, 3, 1))
    assert pos.status == "not_started"


def test_after_programme_ends_is_beyond_duration():
    pos = parse_registration_no("2301289262").position_on(date(2027, 7, 1))
    assert pos.year_of_study == 5
    assert pos.status == "beyond_duration"


def test_two_year_programme_ends_after_year_2():
    s = parse_registration_no("2306289001")  # MBA
    assert s.position_on(date(2024, 8, 1)).status == "active"
    assert s.position_on(date(2025, 8, 1)).status == "beyond_duration"


def test_custom_calendar_changes_the_semester_boundary():
    cal = AcademicCalendar(odd_semester_start_month=8)
    assert academic_year_start(date(2023, 7, 15), cal) == 2022
    pos = position_on(admission_year=2023, total_years=4, entry_year=1, on=date(2023, 7, 15),
                      calendar=cal)  # fmt: skip
    assert pos.status == "not_started"


@pytest.mark.parametrize("month", [0, 13, -1])
def test_invalid_calendar_month_is_rejected(month):
    with pytest.raises(ValueError, match="1-12"):
        AcademicCalendar(odd_semester_start_month=month)
