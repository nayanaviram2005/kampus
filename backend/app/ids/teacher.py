"""BPUT teacher ID: ``T`` + 9 digits.

Standard layout   T YY DD CCC SS    year, discipline code, college, serial
2017 variant      T 17 S CCC SSS    year, one-digit sub-code, college, 3-digit serial

The year is when BPUT generated the ID, NOT the joining date. The discipline code is a
registration label, NOT the teacher's current department.

The two layouts overlap for 2017 IDs, so the parser checks which reading gives a known
college. If both do (or, for 2017, neither does) it refuses to guess and sets
``needs_confirmation`` with both candidate readings for a human to decide.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass

from app.ids.errors import InvalidIdError, clean
from app.reference.tables import COLLEGES, DISCIPLINES, HOME_COLLEGE_CODE, College, Discipline

_PATTERN = re.compile(r"T[0-9]{9}")
_VARIANT_YEAR = 17


@dataclass(frozen=True)
class Reading:
    """One way of splitting the digits."""

    layout: str  # "standard" or "variant_2017"
    discipline_code: str | None
    sub_code: str | None
    college_code: str
    serial: str


@dataclass(frozen=True)
class TeacherId:
    teacher_id: str
    id_issue_year: int
    layout: str  # "standard", "variant_2017" or "unresolved"
    discipline_code: str | None
    discipline: Discipline | None
    college_code: str | None
    college: College | None
    serial: str | None
    transferred_in: bool | None  # None when the college cannot be determined
    needs_confirmation: bool
    candidates: tuple[Reading, ...]
    warnings: tuple[str, ...]


def _readings(digits: str) -> tuple[Reading, Reading | None]:
    standard = Reading("standard", digits[2:4], None, digits[4:7], digits[7:9])
    variant = None
    if int(digits[0:2]) == _VARIANT_YEAR:
        variant = Reading("variant_2017", None, digits[2], digits[3:6], digits[6:9])
    return standard, variant


def parse_teacher_id(
    raw: object,
    *,
    disciplines: Mapping[str, Discipline] = DISCIPLINES,
    colleges: Mapping[str, College] = COLLEGES,
    home_college: str = HOME_COLLEGE_CODE,
) -> TeacherId:
    text = clean(raw).upper()
    if not text:
        raise InvalidIdError("empty", "Teacher ID is empty")
    if not _PATTERN.fullmatch(text):
        if not text.startswith("T"):
            raise InvalidIdError("bad_prefix", "Teacher ID must start with T")
        raise InvalidIdError("bad_format", "Teacher ID must be T followed by 9 digits")

    digits = text[1:]
    year = 2000 + int(digits[0:2])
    standard, variant = _readings(digits)

    std_known = standard.college_code in colleges
    var_known = variant is not None and variant.college_code in colleges

    warnings: list[str] = []
    chosen: Reading | None
    needs_confirmation = False
    candidates: tuple[Reading, ...] = ()

    if variant is None:
        chosen = standard
    elif std_known and not var_known:
        chosen = standard
    elif var_known and not std_known:
        chosen = variant
    else:
        # Both readings name a known college, or neither does: guessing could mis-file a person.
        chosen = None
        needs_confirmation = True
        candidates = (standard, variant)
        warnings.append("2017 ID can be read two ways; confirm which layout applies")

    if chosen is None:
        return TeacherId(
            teacher_id=text, id_issue_year=year, layout="unresolved", discipline_code=None,
            discipline=None, college_code=None, college=None, serial=None, transferred_in=None,
            needs_confirmation=True, candidates=candidates, warnings=tuple(warnings),
        )  # fmt: skip

    college = colleges.get(chosen.college_code)
    discipline = disciplines.get(chosen.discipline_code) if chosen.discipline_code else None

    if chosen.layout == "variant_2017":
        warnings.append("2017 layout carries no discipline code")
    elif discipline is None:
        warnings.append(f"unknown discipline code {chosen.discipline_code}")
    if college is None:
        warnings.append(f"unknown college code {chosen.college_code}")

    return TeacherId(
        teacher_id=text,
        id_issue_year=year,
        layout=chosen.layout,
        discipline_code=chosen.discipline_code,
        discipline=discipline,
        college_code=chosen.college_code,
        college=college,
        serial=chosen.serial,
        transferred_in=chosen.college_code != home_college,
        needs_confirmation=needs_confirmation,
        candidates=candidates,
        warnings=tuple(warnings),
    )
