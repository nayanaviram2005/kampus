"""Where a student is in their programme on a given date. Always derived, never stored."""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class AcademicCalendar:
    """The odd semester starts in ``odd_semester_start_month`` (July by default)."""

    odd_semester_start_month: int = 7

    def __post_init__(self) -> None:
        if not 1 <= self.odd_semester_start_month <= 12:
            raise ValueError("odd_semester_start_month must be 1-12")


@dataclass(frozen=True)
class AcademicPosition:
    year_of_study: int
    semester: int
    status: str  # "active", "not_started" or "beyond_duration"


def academic_year_start(on: date, calendar: AcademicCalendar) -> int:
    """The calendar year in which the academic year containing ``on`` began."""
    return on.year if on.month >= calendar.odd_semester_start_month else on.year - 1


def position_on(
    *,
    admission_year: int,
    total_years: int,
    entry_year: int,
    on: date,
    calendar: AcademicCalendar | None = None,
) -> AcademicPosition:
    """Year and semester of a student on ``on``.

    A lateral-entry student admitted in 2023 joins year 2, so in the 2023-24 academic year
    they are in year 2 (semester 3), not year 1.
    """
    cal = calendar or AcademicCalendar()
    year = academic_year_start(on, cal) - admission_year + entry_year
    in_odd_half = on.month >= cal.odd_semester_start_month
    semester = 2 * year - 1 if in_odd_half else 2 * year
    if year < entry_year:
        status = "not_started"
    elif year > total_years:
        status = "beyond_duration"
    else:
        status = "active"
    return AcademicPosition(year_of_study=year, semester=semester, status=status)
