from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_session, settled_principal
from app.ids.errors import InvalidIdError
from app.models import Student
from app.security import policy
from app.security.principal import Principal
from app.services.profile import get_staff_profile, get_student_profile

router = APIRouter(prefix="/api", tags=["people"])
_NOT_FOUND = HTTPException(404, "not found")


@router.get("/students/{registration_no}")
def student_profile(
    registration_no: str,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    """One key in, the linked record out, filtered to what the caller may see."""
    try:
        profile = get_student_profile(session, registration_no)
    except InvalidIdError as exc:
        raise HTTPException(422, exc.message) from None
    if profile is None:
        raise _NOT_FOUND
    student = session.scalars(
        select(Student)
        .where(Student.registration_no == profile["registration_no"])
        .options(selectinload(Student.branch))
    ).one()
    visible = policy.filter_student_profile(
        profile, policy.student_relations(session, who, student)
    )
    if visible is None:
        raise _NOT_FOUND  # same answer as "no such student": do not confirm existence
    if who.kind == "staff" and who.key != student.registration_no:
        from app.services.privacy import log_access

        log_access(session, who, student, "student profile")
    return visible


@router.get("/staff/{staff_code}")
def staff_profile(
    staff_code: str,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    profile = get_staff_profile(session, staff_code)
    visible = policy.filter_staff_profile(profile, who) if profile else None
    if visible is None:
        raise _NOT_FOUND
    return visible
