from datetime import date

import pytest

from app.ids.errors import InvalidIdError
from app.ids.student import parse_registration_no


def test_decodes_the_reference_example():
    s = parse_registration_no("2301289262")
    assert s.admission_year == 2023
    assert s.programme_code == "01"
    assert s.programme.name == "B.Tech"
    assert s.entry_type == "regular"
    assert s.college_code == "289"
    assert s.college.name == "Trident Academy of Technology"
    assert s.serial == "262"
    assert s.expected_graduation_year == 2027
    assert s.batch_label == "2023-27"
    assert s.warnings == ()


def test_lateral_entry_graduates_a_year_earlier():
    s = parse_registration_no("2321289005")
    assert s.entry_type == "lateral"
    assert s.expected_graduation_year == 2026
    assert s.batch_label == "2023-26"


@pytest.mark.parametrize(
    ("number", "name", "grad"),
    [("2305289001", "MCA", 2025), ("2306289001", "MBA", 2025), ("2307289001", "M.Tech", 2025)],
)
def test_postgraduate_programmes_at_home_college(number, name, grad):
    s = parse_registration_no(number)
    assert s.programme.name == name
    assert s.expected_graduation_year == grad
    assert s.warnings == ()


def test_serial_keeps_leading_zeros():
    assert parse_registration_no("2301289007").serial == "007"


def test_unknown_programme_is_a_warning_not_an_error():
    s = parse_registration_no("2399289001")
    assert s.programme is None
    assert s.expected_graduation_year is None
    assert s.batch_label is None
    assert s.position_on(date(2026, 12, 6)) is None
    assert "unknown programme code 99" in s.warnings


def test_unknown_college_is_a_warning_not_an_error():
    s = parse_registration_no("2301206001")
    assert s.college is None
    assert "unknown college code 206" in s.warnings


def test_programme_not_offered_at_college_is_flagged():
    s = parse_registration_no("2302289001")  # B.Pharm is not run at 289
    assert s.programme.name == "B.Pharm"
    assert any("not known to run" in w for w in s.warnings)


def test_trims_whitespace_and_accepts_odia_digits():
    assert parse_registration_no("  2301289262\n").registration_no == "2301289262"
    odia = "".join(chr(0x0B66 + int(d)) for d in "2301289262")
    assert parse_registration_no(odia).registration_no == "2301289262"
    fullwidth = "".join(chr(0xFF10 + int(d)) for d in "2301289262")
    assert parse_registration_no(fullwidth).registration_no == "2301289262"


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("", "empty"),
        ("   ", "empty"),
        ("230128926", "wrong_length"),
        ("23012892620", "wrong_length"),
        ("230128926X", "bad_characters"),
        ("2301 289262", "bad_characters"),
        ("2301-289262", "bad_characters"),
        ("T210128909", "bad_characters"),
        ("2301289262²", "bad_characters"),  # superscript two must not count as a digit
        (None, "not_text"),
        (2301289262, "not_text"),
    ],
)
def test_rejects_malformed_input(raw, code):
    with pytest.raises(InvalidIdError) as exc:
        parse_registration_no(raw)
    assert exc.value.code == code


def test_custom_lookup_tables_are_honoured():
    s = parse_registration_no("2301289262", programmes={}, colleges={})
    assert s.programme is None and s.college is None
    assert len(s.warnings) == 2
