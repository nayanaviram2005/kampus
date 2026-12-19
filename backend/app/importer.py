"""Load a college's own students from a CSV file.

    python -m app.importer students students.csv             check only, writes nothing
    python -m app.importer students students.csv --commit    load the rows that passed

Rows that fail are listed with the line number and the reason, and are skipped; the rest load.
Nothing is ever overwritten: a registration number that already exists is reported, not updated.
Template: docs/templates/students.csv
"""

import argparse
import csv
import sys
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.ids.student import InvalidIdError, parse_registration_no
from app.models import Branch, Student
from app.services.reference import load_reference

REQUIRED = [
    "registration_no", "full_name", "date_of_birth", "gender", "mobile", "college_email",
    "branch_code", "residence_type", "permanent_address",
]  # fmt: skip
OPTIONAL = ["personal_email", "preferred_language", "permanent_district", "permanent_pin"]
SOURCE = "csv-import"


@dataclass
class Report:
    total: int = 0
    loaded: int = 0
    problems: list[tuple[int, str]] = field(default_factory=list)


def _date(text: str) -> date:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    raise ValueError("date_of_birth must look like 2005-08-17 or 17/08/2005")


def import_students(session: Session, rows: list[dict], *, commit: bool) -> Report:
    ref = load_reference(session)
    branches = {b.code.upper(): b for b in session.scalars(select(Branch))}
    seen_reg = set(session.scalars(select(Student.registration_no)))
    seen_mail = set(session.scalars(select(Student.college_email)))
    report = Report()

    for line, raw in enumerate(rows, start=2):  # line 1 is the header
        report.total += 1
        row = {k: (v or "").strip() for k, v in raw.items() if k}
        try:
            missing = [c for c in REQUIRED if not row.get(c)]
            if missing:
                raise ValueError("missing: " + ", ".join(missing))
            sid = parse_registration_no(
                row["registration_no"], programmes=ref.programmes, colleges=ref.colleges
            )
            if settings.college_code and sid.college_code != settings.college_code:
                raise ValueError(f"this installation serves college {settings.college_code} only")
            if sid.registration_no in seen_reg:
                raise ValueError("registration number already exists")
            if row["college_email"].lower() in seen_mail:
                raise ValueError("college email already used")
            branch = branches.get(row["branch_code"].upper())
            if branch is None:
                raise ValueError(f"unknown branch_code {row['branch_code']!r}")
            mobile = "".join(ch for ch in row["mobile"] if ch.isdigit())[-10:]
            if len(mobile) != 10 or mobile[0] not in "6789":
                raise ValueError("mobile must be a 10-digit Indian mobile number")
            gender = row["gender"].upper()[:1]
            if gender not in ("M", "F", "O"):
                raise ValueError("gender must be M, F or O")
            residence = row["residence_type"].lower().replace(" ", "_")
            if residence not in ("hosteller", "day_scholar"):
                raise ValueError("residence_type must be hosteller or day_scholar")
            language = (row.get("preferred_language") or "en").lower()
            if language not in ("en", "or", "hi"):
                raise ValueError("preferred_language must be en, or or hi")
            if "@" not in row["college_email"]:
                raise ValueError("college_email is not an email address")
            student = Student(
                registration_no=sid.registration_no, full_name=row["full_name"], gender=gender,
                date_of_birth=_date(row["date_of_birth"]), mobile=mobile,
                college_email=row["college_email"].lower(),
                personal_email=row.get("personal_email") or None, preferred_language=language,
                first_admission_date=date(sid.admission_year, 8, 1), branch=branch,
                residence_type=residence,
                curfew_category="standard" if residence == "hosteller" else None,
                permanent_address=row["permanent_address"],
                permanent_district=row.get("permanent_district") or None,
                permanent_state="Odisha", permanent_pin=row.get("permanent_pin") or None,
                import_source=SOURCE,
            )  # fmt: skip
        except (ValueError, InvalidIdError) as exc:
            report.problems.append((line, str(exc)))
            continue
        seen_reg.add(student.registration_no)
        seen_mail.add(student.college_email)
        report.loaded += 1
        if commit:
            session.add(student)
    if commit:
        session.flush()
    return report


def main() -> int:  # pragma: no cover - thin command line wrapper
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("what", choices=["students"])
    parser.add_argument("file")
    parser.add_argument("--commit", action="store_true", help="write the valid rows")
    args = parser.parse_args()
    with open(args.file, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        header = [h.strip() for h in (reader.fieldnames or [])]
        gone = [c for c in REQUIRED if c not in header]
        if gone:
            print("The file is missing columns:", ", ".join(gone))
            return 2
        rows = list(reader)
    with SessionLocal() as session:
        report = import_students(session, rows, commit=args.commit)
        if args.commit:
            session.commit()
    for line, why in report.problems:
        print(f"  line {line}: {why}")
    verb = "loaded" if args.commit else "would load"
    print(f"{report.total} rows: {verb} {report.loaded}, skipped {len(report.problems)}.")
    if not args.commit:
        print("Nothing was written. Run again with --commit to load them.")
    return 0 if not report.problems else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
