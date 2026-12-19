"""Role-based access control in one place.

Roles are held by staff (`StaffRole`, optionally scoped to a hostel, department, gate, mess or
trade). Students have the implicit role `student`. What a role may do is listed here, once, and
three things read it: new endpoints (`require`), the web app (`/api/me/permissions`, to show only
what a person can use), and the tests. The older workflows enforce the same rules through their
own state-machine guards, which also check scope (a warden only for her own hostel).

Rules that never bend:
* the server decides; the app hiding a button is a courtesy;
* nobody changes their own roles;
* an admin can hand out day-to-day roles, but only a super admin creates admins, principals or
  grievance officers, and the last super admin cannot be removed;
* every grant and revoke is written to the audit chain.
"""

from fastapi import Depends, HTTPException

from app.api.deps import settled_principal
from app.models.people import ROLES
from app.security.principal import Principal

TOP = ("admin", "super_admin")

EVERYONE = ("student", *ROLES)

PERMISSIONS: dict[str, tuple[str, ...]] = {
    "self": EVERYONE,  # any signed-in person; the data itself is still filtered per person
    "fees.self": ("student",),
    "certificate.request": ("student",),
    "visitor.host": ("student",),
    "transport.ride": ("student",),
    "privacy.self": ("student",),
    # requests and gate
    "complaint.create": ("student",),
    "complaint.manage": ("warden", *TOP),
    "complaint.work": ("technician",),
    "gatepass.request": ("student",),
    "gatepass.decide": ("warden", "proctor", "hod", *TOP),
    "gatepass.scan": ("guard",),
    "visitor.gate": ("guard", *TOP),
    "rollcall.take": ("warden", *TOP),
    "sos.raise": ("student",),
    "sos.respond": ("warden", "guard", "principal", *TOP),
    # certificates and money
    "certificate.process": ("clerk", "accounts", "hod", *TOP),
    "certificate.sign": ("principal", "vice_principal", "super_admin"),
    "fees.counter": ("accounts", "clerk", "principal", *TOP),
    "fees.reverse": ("principal", *TOP),
    "finance.decide": ("accounts", "principal", *TOP),
    "finance.concession": ("principal", *TOP),
    # community
    "forum.post": ("student",),
    "forum.reply": ("warden", "hod", "principal", *TOP),
    "forum.moderate": TOP,
    "grievance.file": ("student",),
    "grievance.handle": ("grievance", "principal"),
    "notice.publish": ("clerk", "warden", "hod", "principal", *TOP),
    "transport.manage": TOP,
    "residence.change": ("warden", *TOP),
    # academics
    "attendance.mark": ("faculty", "hod"),
    "attendance.view_all": ("hod", "principal", *TOP),
    "academics.self": ("student",),  # own attendance and published marks
    "marks.enter": ("faculty", "hod"),
    "marks.publish": ("hod", "principal", *TOP),
    "marks.correct": ("hod", "principal", *TOP),
    "academics.setup": ("hod", *TOP),
    # learning and campus life
    "learn.self": ("student",),  # timetable, assignments, exams, results, calendar, placements
    "class.teach": ("faculty", "hod", *TOP),  # notices, assignments and timetable of own classes
    "leave.request": ("student",),
    "leave.decide": ("proctor", "hod", *TOP),  # then narrowed to the student's own proctor / HoD
    "exam.manage": ("hod", "exam_cell", *TOP),
    "exam.verify": ("faculty", "hod", *TOP),  # invigilators check hall tickets
    "mess.self": ("student",),
    "mess.manage": ("mess_manager", *TOP),
    "library.self": ("student",),
    "library.run": ("librarian", *TOP),
    "placement.manage": ("hod", "placement", "principal", "vice_principal", *TOP),
    # sections: the service desk, charges, the Examination section, rates
    "service.request": ("student",),
    "section.work": ROLES,  # any staff member; each section then checks they work in it
    "exam.cell": ("exam_cell", "hod", "principal", "vice_principal", *TOP),
    "charges.self": ("student",),
    "rates.manage": ("accounts", "principal", *TOP),
    "tech.admin": ("tech_admin", *TOP),
    # working sections
    "hostel.manage": ("warden", "principal", "vice_principal", *TOP),
    "venue.manage": ("estates", "principal", "vice_principal", *TOP),
    "stores.manage": ("stores", "principal", "vice_principal", *TOP),
    "health.care": ("health", *TOP),
    "alumni.manage": ("alumni", "principal", *TOP),
    "feedback.view": ("faculty", "hod", "principal", "vice_principal", *TOP),
    "feedback.manage": ("hod", "principal", "vice_principal", *TOP),
    "electives.manage": ("hod", "principal", "vice_principal", *TOP),
    "student.life": ("student",),
    "hr.manage": ("hr_officer", "principal", "vice_principal", *TOP),
    "research.manage": ("research", "principal", "vice_principal", *TOP),
    "activities.manage": ("activities", "principal", "vice_principal", *TOP),
    # clubs
    "club.manage": TOP,  # create clubs, appoint leaders
    "club.lead": ("student:leader",),  # a student the admin appointed for that club
    # administration
    "admin.roles": TOP,
    "admin.holidays": TOP,
    "admin.import": TOP,
    "access_log.view": ("principal", *TOP),
    "dashboard.view": ("proctor", "faculty", "warden", "hod", "clerk", "principal", *TOP),
}

# What an admin may hand out. Anything else needs a super admin.
ADMIN_GRANTABLE = {
    "faculty",
    "proctor",
    "warden",
    "technician",
    "mess_manager",
    "clerk",
    "accounts",
    "guard",
    "hod",
    "librarian",
    "exam_cell",
    "placement",
    "health",
    "estates",
    "stores",
    "hr_officer",
    "activities",
    "research",
    "alumni",
}
# The scope a role must carry.
SCOPE_FIELD = {
    "warden": "hostel_id", "hod": "department_id", "guard": "gate_id",
    "mess_manager": "mess_id", "technician": "trade",
}  # fmt: skip

for _perm, _roles in PERMISSIONS.items():
    unknown = {r for r in _roles if r not in ROLES and not r.startswith("student")}
    if unknown:
        raise RuntimeError(f"{_perm}: unknown roles {unknown}")


def permissions_of(who: Principal) -> list[str]:
    roles = set(who.roles)
    return sorted(p for p, allowed in PERMISSIONS.items() if roles & set(allowed))


def can(who: Principal, permission: str) -> bool:
    return bool(set(who.roles) & set(PERMISSIONS.get(permission, ())))


_SETTLED = Depends(settled_principal)


def require(permission: str):
    """FastAPI dependency: 403 unless the caller's role carries this permission."""
    if permission not in PERMISSIONS:
        raise KeyError(permission)

    def dep(who: Principal = _SETTLED) -> Principal:
        if not can(who, permission):
            raise HTTPException(403, "your role does not allow this")
        return who

    return dep


def may_grant(who: Principal, role: str) -> bool:
    if who.kind != "staff":
        return False
    if who.has_role("super_admin"):
        return role in ROLES
    return who.has_role("admin") and role in ADMIN_GRANTABLE
