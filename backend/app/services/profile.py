"""One key in, the whole linked record out.

Type or scan a registration number and everything attached to it follows: derived facts from
the ID, branch and section, proctor, current bed and hostel, guardians and dues.

NOTE: these functions return the full record. Block 3 adds the per-role field filtering
(a guard sees name, photo and pass status only); API routes must never call these directly
without it.
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.ids.academic import AcademicCalendar
from app.ids.student import parse_registration_no
from app.ids.teacher import parse_teacher_id
from app.models import BedAllotment, Staff, Student, StudentDue
from app.services.reference import load_reference


def get_student_profile(
    session: Session,
    registration_no: str,
    *,
    on: date | None = None,
    calendar: AcademicCalendar | None = None,
) -> dict | None:
    """Raises InvalidIdError for text that is not a registration number; None if not enrolled."""
    ref = load_reference(session)
    sid = parse_registration_no(registration_no, programmes=ref.programmes, colleges=ref.colleges)

    student = session.scalar(
        select(Student)
        .where(Student.registration_no == sid.registration_no)
        .options(
            selectinload(Student.branch),
            selectinload(Student.section),
            selectinload(Student.proctor),
            selectinload(Student.mess),
            selectinload(Student.guardian_links),
        )
    )
    if student is None:
        return None

    on = on or date.today()
    position = sid.position_on(on, calendar)

    allotment = session.scalar(
        select(BedAllotment).where(
            BedAllotment.student_id == student.id, BedAllotment.to_date.is_(None)
        )
    )
    residence: dict = {"type": student.residence_type}
    if allotment:
        room = allotment.bed.room
        residence |= {
            "hostel": room.block.hostel.name,
            "block": room.block.name,
            "room": room.number,
            "bed": allotment.bed.label,
            "since": allotment.from_date,
            "mess": student.mess.name if student.mess else None,
        }

    dues = session.scalars(select(StudentDue).where(StudentDue.student_id == student.id)).all()
    outstanding = sum(d.amount_due - d.amount_paid for d in dues if d.amount_paid < d.amount_due)
    overdue = [d.fee_head.code for d in dues if d.amount_paid < d.amount_due and d.due_date < on]

    return {
        "registration_no": student.registration_no,
        "identity": {
            "full_name": student.full_name,
            "date_of_birth": student.date_of_birth,
            "gender": student.gender,
            "mobile": student.mobile,
            "college_email": student.college_email,
            "preferred_language": student.preferred_language,
            "device_type": student.device_type,
        },
        "derived": {
            "admission_year": sid.admission_year,
            "programme": sid.programme.name if sid.programme else None,
            "entry_type": sid.entry_type,
            "college": sid.college.name if sid.college else None,
            "batch": sid.batch_label,
            "expected_graduation_year": sid.expected_graduation_year,
            "year_of_study": position.year_of_study if position else None,
            "semester": position.semester if position else None,
            "programme_status": position.status if position else None,
            "warnings": list(sid.warnings),
        },
        "academic": {
            "branch": student.branch.name,
            "section": student.section.label if student.section else None,
            "class_roll_no": student.class_roll_no,
            "academic_status": student.academic_status,
            "backlog_count": student.backlog_count,
            "proctor": _staff_brief(student.proctor),
        },
        "residence": residence,
        "guardians": [
            {
                "name": link.guardian.full_name,
                "relation": link.guardian.relation,
                "mobile": link.guardian.mobile,
                "primary": link.is_primary,
                "can_approve_gate_pass": link.can_approve_gate_pass,
            }
            for link in student.guardian_links
        ],
        "finance": {"outstanding_inr": outstanding, "overdue_heads": sorted(overdue)},
    }


def get_staff_profile(session: Session, staff_code: str) -> dict | None:
    """Same idea for staff. Teacher IDs are decoded; other codes are returned as they are."""
    ref = load_reference(session)
    code = staff_code.strip().upper()
    staff = session.scalar(
        select(Staff).where(Staff.staff_code == code).options(selectinload(Staff.roles))
    )
    if staff is None:
        return None

    from_id = None
    if staff.staff_kind == "teacher":
        t = parse_teacher_id(code, disciplines=ref.disciplines, colleges=ref.colleges)
        from_id = {
            "id_issue_year": t.id_issue_year,
            "registered_discipline": t.discipline.name if t.discipline else None,
            "issuing_college": t.college.name if t.college else t.college_code,
            "transferred_in": t.transferred_in,
            "needs_confirmation": t.needs_confirmation,
            "warnings": list(t.warnings),
        }

    return {
        "staff_code": staff.staff_code,
        "kind": staff.staff_kind,
        "full_name": staff.full_name,
        "designation": staff.designation,
        "department": staff.department.name if staff.department else None,
        "joining_date": staff.joining_date,
        "status": staff.status,
        "roles": sorted(
            (
                {
                    "role": r.role,
                    "hostel_id": r.hostel_id,
                    "gate_id": r.gate_id,
                    "mess_id": r.mess_id,
                    "trade": r.trade,
                    "department_id": r.department_id,
                }
                for r in staff.roles
            ),
            key=lambda role: role["role"],
        ),
        "from_id": from_id,
    }


def _staff_brief(staff: Staff | None) -> dict | None:
    if staff is None:
        return None
    return {"staff_code": staff.staff_code, "name": staff.full_name, "mobile": staff.mobile}
