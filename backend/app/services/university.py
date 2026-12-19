# ruff: noqa: E501
"""University view: one line per college, read from the college code inside each registration number
(characters 5 to 7). Read-only counts for the super admin; it does not mix any student's details.
One installation still serves one college's day-to-day work: a college's staff never see another's."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import requests as eng
from app.models import College, Request, ServiceRequest, Student
from app.security.principal import Principal

DONE = ("closed", "completed", "rejected", "cancelled", "withdrawn", "resolved", "declined")


def colleges(session: Session, who: Principal) -> list[dict]:
    if who.kind != "staff" or not who.has_role("super_admin"):
        raise eng.NotAllowed("not allowed")
    code = func.substr(Student.registration_no, 5, 3)
    students = dict(session.execute(select(code, func.count()).group_by(code)).all())
    active = dict(session.execute(select(code, func.count()).where(Student.academic_status == "active").group_by(code)).all())
    wf_open = dict(session.execute(select(code, func.count()).select_from(Request).join(Student, Student.id == Request.requester_student_id).where(Request.status.notin_(DONE)).group_by(code)).all())
    sd_open = dict(session.execute(select(code, func.count()).select_from(ServiceRequest).join(Student, Student.id == ServiceRequest.student_id).where(ServiceRequest.status.in_(("open", "in_progress", "awaiting_signature"))).group_by(code)).all())
    names = {c.code: c for c in session.scalars(select(College))}
    out = []
    for k in sorted(set(students) | set(names)):
        c = names.get(k)
        out.append({"code": k, "name": c.name if c else "Not in the college list", "city": c.city if c else None, "students": students.get(k, 0), "active_students": active.get(k, 0), "open_requests": wf_open.get(k, 0) + sd_open.get(k, 0), "listed": c is not None})
    return [x for x in out if x["students"] or x["listed"]]
