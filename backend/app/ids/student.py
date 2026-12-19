"""Student registration number: ``YY PP CCC SSS`` (10 digits).

Example ``2301289262`` = admitted 2023, programme code 01, college 289, serial 262.
Unknown programme or college codes are reported as warnings, never raised, so a new
code in real data does not crash an import.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from app.ids.academic import AcademicCalendar, AcademicPosition, position_on
from app.ids.errors import InvalidIdError, clean
from app.reference.tables import COLLEGES, PROGRAMMES, College, Programme

_PATTERN = re.compile(r"[0-9]{10}")  # ASCII digits only; str.isdigit() would accept others


@dataclass(frozen=True)
class StudentId:
    registration_no: str
    admission_year: int
    programme_code: str
    programme: Programme | None
    college_code: str
    college: College | None
    serial: str
    warnings: tuple[str, ...]

    @property
    def entry_type(self) -> str | None:
        return self.programme.entry_type if self.programme else None

    @property
    def expected_graduation_year(self) -> int | None:
        p = self.programme
        return self.admission_year + p.total_years - p.entry_year + 1 if p else None

    @property
    def batch_label(self) -> str | None:
        grad = self.expected_graduation_year
        return f"{self.admission_year}-{grad % 100:02d}" if grad else None

    def position_on(
        self, on: date, calendar: AcademicCalendar | None = None
    ) -> AcademicPosition | None:
        if not self.programme:
            return None
        return position_on(
            admission_year=self.admission_year,
            total_years=self.programme.total_years,
            entry_year=self.programme.entry_year,
            on=on,
            calendar=calendar,
        )


def parse_registration_no(
    raw: object,
    *,
    programmes: Mapping[str, Programme] = PROGRAMMES,
    colleges: Mapping[str, College] = COLLEGES,
) -> StudentId:
    text = clean(raw)
    if not text:
        raise InvalidIdError("empty", "Registration number is empty")
    if not _PATTERN.fullmatch(text):
        if not text.isascii() or not text.isdigit():
            raise InvalidIdError("bad_characters", "Registration number must be 10 digits")
        raise InvalidIdError("wrong_length", "Registration number must be exactly 10 digits")

    programme_code, college_code = text[2:4], text[4:7]
    programme = programmes.get(programme_code)
    college = colleges.get(college_code)

    warnings: list[str] = []
    if programme is None:
        warnings.append(f"unknown programme code {programme_code}")
    if college is None:
        warnings.append(f"unknown college code {college_code}")
    elif (
        programme is not None
        and college.programmes_offered is not None
        and programme_code not in college.programmes_offered
    ):
        warnings.append(f"programme {programme_code} is not known to run at college {college_code}")

    return StudentId(
        registration_no=text,
        admission_year=2000 + int(text[0:2]),
        programme_code=programme_code,
        programme=programme,
        college_code=college_code,
        college=college,
        serial=text[7:10],
        warnings=tuple(warnings),
    )
