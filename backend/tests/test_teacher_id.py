import pytest

from app.ids.errors import InvalidIdError
from app.ids.teacher import parse_teacher_id
from app.reference.tables import College


@pytest.mark.parametrize(
    ("raw", "year", "code", "name", "serial"),
    [
        ("T210128909", 2021, "01", "B.Tech / Engineering", "09"),
        ("T080528901", 2008, "05", "MCA / Computer Applications", "01"),
        ("T240728933", 2024, "07", "M.Tech / PG Engineering", "33"),
        ("T210928913", 2021, "09", "Mathematics", "13"),
    ],
)
def test_standard_layout(raw, year, code, name, serial):
    t = parse_teacher_id(raw)
    assert t.layout == "standard"
    assert t.id_issue_year == year
    assert t.discipline_code == code
    assert t.discipline.name == name
    assert t.college_code == "289"
    assert t.college.name == "Trident Academy of Technology"
    assert t.serial == serial
    assert t.transferred_in is False
    assert t.needs_confirmation is False
    assert t.warnings == ()


def test_teacher_from_another_college_with_unknown_discipline():
    t = parse_teacher_id("T153520601")
    assert t.id_issue_year == 2015
    assert t.college_code == "206"
    assert t.college is None
    assert t.transferred_in is True
    assert t.discipline is None
    assert t.needs_confirmation is False
    assert "unknown discipline code 35" in t.warnings
    assert "unknown college code 206" in t.warnings


def test_2017_variant_resolves_when_only_it_names_a_known_college():
    t = parse_teacher_id("T171289839")
    assert t.layout == "variant_2017"
    assert t.college_code == "289"
    assert t.serial == "839"
    assert t.discipline is None
    assert t.transferred_in is False
    assert t.needs_confirmation is False
    assert "2017 layout carries no discipline code" in t.warnings


def test_2017_standard_reading_wins_when_only_it_names_a_known_college():
    t = parse_teacher_id("T121728901")  # 2012 ID, plain standard layout
    assert t.layout == "standard"
    assert t.discipline.name.startswith("Computer Science")
    t17 = parse_teacher_id("T171228901")  # 2017, standard reading has college 289
    assert t17.layout == "standard"
    assert t17.discipline_code == "12"
    assert t17.college_code == "289"


def test_2017_id_that_fits_neither_layout_needs_confirmation():
    t = parse_teacher_id("T171220601")
    assert t.layout == "unresolved"
    assert t.needs_confirmation is True
    assert len(t.candidates) == 2
    assert t.college_code is None and t.transferred_in is None


def test_2017_id_that_fits_both_layouts_needs_confirmation():
    colleges = {
        "289": College("289", "Home", "X"),
        "128": College("128", "Other", "Y"),
    }
    # T170128900: the standard layout reads college 289, the 2017 variant reads college 128.
    t = parse_teacher_id("T170128900", colleges=colleges)
    assert t.layout == "unresolved"
    assert t.needs_confirmation is True
    assert {c.layout for c in t.candidates} == {"standard", "variant_2017"}


def test_normalises_case_and_whitespace():
    assert parse_teacher_id("  t210128909 ").teacher_id == "T210128909"


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("", "empty"),
        ("210128909", "bad_prefix"),
        ("X210128909", "bad_prefix"),
        ("T21012890", "bad_format"),
        ("T2101289099", "bad_format"),
        ("T21012890A", "bad_format"),
        ("T2101-28909", "bad_format"),
        (None, "not_text"),
    ],
)
def test_rejects_malformed_input(raw, code):
    with pytest.raises(InvalidIdError) as exc:
        parse_teacher_id(raw)
    assert exc.value.code == code


def test_teacher_and_student_code_tables_are_independent():
    from app.ids.student import parse_registration_no

    assert parse_teacher_id("T210928913").discipline.name == "Mathematics"
    assert parse_registration_no("2309289001").programme.name == "M.Arch / M.Plan"
