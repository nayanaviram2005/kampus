"""Reference lookup tables for registration numbers and teacher IDs.

These are DATA, not logic. Block 2 loads them into editable database tables so a college
administrator can correct a code without a code change. Until then the parsers read these
dictionaries, and accept replacements as arguments so tests can supply their own.

Every row is marked ``verified=False``: the mappings come from a pasted summary of BPUT
numbering, not from an official BPUT key. Check them against real records before relying
on them.
"""

from dataclasses import dataclass

HOME_COLLEGE_CODE = "289"  # Trident Academy of Technology, Bhubaneswar


@dataclass(frozen=True)
class College:
    code: str
    name: str
    city: str
    # Programme codes this college runs. None = not known, so no claim is made either way.
    programmes_offered: frozenset[str] | None = None
    verified: bool = False


@dataclass(frozen=True)
class Programme:
    """A student programme code (digits 3-4 of a registration number)."""

    code: str
    name: str
    level: str  # "UG", "PG" or "Integrated"
    entry_type: str  # "regular" or "lateral"
    total_years: int  # length of the full programme
    entry_year: int  # year of study a student of this entry type joins (1 regular, 2 lateral)
    verified: bool = False


@dataclass(frozen=True)
class Discipline:
    """A teacher registration code (characters 4-5 of a teacher ID)."""

    code: str
    name: str
    kind: str  # "programme", "discipline" or "legacy"
    verified: bool = False


COLLEGES: dict[str, College] = {
    "289": College(
        "289",
        "Trident Academy of Technology",
        "Bhubaneswar",
        programmes_offered=frozenset({"01", "21", "05", "06", "07"}),
    ),
}

PROGRAMMES: dict[str, Programme] = {
    p.code: p
    for p in (
        Programme("01", "B.Tech", "UG", "regular", 4, 1),
        Programme("21", "B.Tech (Lateral Entry)", "UG", "lateral", 4, 2),
        Programme("02", "B.Pharm", "UG", "regular", 4, 1),
        Programme("22", "B.Pharm (Lateral Entry)", "UG", "lateral", 4, 2),
        Programme("03", "B.Arch", "UG", "regular", 5, 1),
        Programme("04", "BHMCT", "UG", "regular", 4, 1),
        Programme("05", "MCA", "PG", "regular", 2, 1),
        Programme("25", "MCA (Lateral Entry, legacy)", "PG", "lateral", 3, 2),
        Programme("06", "MBA", "PG", "regular", 2, 1),
        Programme("07", "M.Tech", "PG", "regular", 2, 1),
        Programme("08", "M.Pharm", "PG", "regular", 2, 1),
        Programme("09", "M.Arch / M.Plan", "PG", "regular", 2, 1),
        Programme("10", "Integrated M.Sc. / MAM", "Integrated", "regular", 5, 1),
        Programme("11", "Integrated M.Sc. / MAM", "Integrated", "regular", 5, 1),
    )
}

# Teacher codes mix programmes and subjects, so they are a separate table. The same digits
# mean different things for students (student 09 = M.Arch, teacher 09 = Mathematics).
DISCIPLINES: dict[str, Discipline] = {
    d.code: d
    for d in (
        Discipline("01", "B.Tech / Engineering", "programme"),
        Discipline("02", "B.Tech / Allied Engineering", "programme"),
        Discipline("05", "MCA / Computer Applications", "programme"),
        Discipline("06", "MBA / Management", "programme"),
        Discipline("07", "M.Tech / PG Engineering", "programme"),
        Discipline("09", "Mathematics", "discipline"),
        Discipline("10", "Chemistry", "discipline"),
        Discipline("11", "Physics", "discipline"),
        Discipline("12", "Environmental Science / Life Sciences", "discipline"),
        Discipline("13", "English / Humanities", "discipline"),
        Discipline("17", "Computer Science & Engineering (legacy)", "legacy"),
        Discipline("18", "Electronics & Communication (legacy)", "legacy"),
        Discipline("20", "Electrical / Mechanical / Core Engineering (legacy)", "legacy"),
    )
}
