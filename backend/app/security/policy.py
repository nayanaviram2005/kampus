"""Who may see which part of whose record.

Two layers, both deny-by-default:
  1. Object level: how is this person related to THIS student (self, proctor, hostel warden...)?
     Being a "warden" is not enough; it must be the warden of the hostel the student lives in.
  2. Field level: each relation exposes only named fields (a guard sees a name and nothing else).
A person with several relations sees the union. No relation means no access, and the API
answers "not found" so it does not confirm that the record exists.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import BedAllotment, Block, Room, Student
from app.security.principal import Principal

ALL = "*"

# relation -> section -> ALL or the allowed field names
STUDENT_VIEW: dict[str, dict[str, object]] = {
    "self": {s: ALL for s in ("identity", "derived", "academic", "residence", "guardians",
                              "finance")},
    "admin": {s: ALL for s in ("identity", "derived", "academic", "residence", "guardians",
                               "finance")},
    "registrar": {"identity": ALL, "derived": ALL, "academic": ALL},
    "accounts": {
        "identity": {"full_name", "mobile", "college_email"},
        "derived": {"programme", "batch"},
        "finance": ALL,
    },
    "proctor": {
        "identity": {"full_name", "gender", "mobile", "college_email", "preferred_language",
                     "device_type"},
        "derived": ALL, "academic": ALL, "residence": ALL, "guardians": ALL,
    },
    "hod": {
        "identity": {"full_name", "gender", "college_email"},
        "derived": ALL, "academic": ALL,
    },
    "warden": {
        "identity": {"full_name", "gender", "mobile"},
        "derived": {"batch", "year_of_study"},
        "academic": {"branch"},
        "residence": ALL,
        "guardians": {"name", "relation", "mobile", "primary"},
    },
    "guard": {"identity": {"full_name"}},
}  # fmt: skip

STAFF_DIRECTORY = {"staff_code", "full_name", "designation", "department"}


def student_relations(session: Session, who: Principal, student: Student) -> set[str]:
    if who.kind == "student":
        return {"self"} if who.id == student.id else set()

    relations: set[str] = set()
    if who.has_role("admin", "super_admin"):
        relations.add("admin")
    if who.has_role("clerk"):
        relations.add("registrar")
    if who.has_role("accounts"):
        relations.add("accounts")
    if who.has_role("guard"):
        relations.add("guard")
    if student.proctor_id == who.id:
        relations.add("proctor")
    if any(
        s.role == "hod"
        and s.department_id is not None
        and s.department_id == student.branch.department_id
        for s in who.scopes
    ):
        relations.add("hod")

    warden_hostels = {s.hostel_id for s in who.scopes if s.role == "warden" and s.hostel_id}
    if warden_hostels:
        hostel_id = session.scalar(
            select(Block.hostel_id)
            .join(Room, Room.block_id == Block.id)
            .join(BedAllotment, BedAllotment.bed.has(room_id=Room.id))
            .where(BedAllotment.student_id == student.id, BedAllotment.to_date.is_(None))
        )
        if hostel_id in warden_hostels:
            relations.add("warden")
    return relations


def filter_student_profile(profile: dict, relations: set[str]) -> dict | None:
    """Keep only what the relations allow. None when there is no relation at all."""
    rules = [STUDENT_VIEW[r] for r in relations if r in STUDENT_VIEW]
    if not rules:
        return None
    out: dict = {"registration_no": profile["registration_no"]}
    for section, value in profile.items():
        if section == "registration_no":
            continue
        grants = [rule[section] for rule in rules if section in rule]
        if not grants:
            continue
        if ALL in grants:
            out[section] = value
            continue
        allowed = set().union(*grants)
        if isinstance(value, list):
            out[section] = [{k: v for k, v in item.items() if k in allowed} for item in value]
        else:
            out[section] = {k: v for k, v in value.items() if k in allowed}
    return out


def filter_staff_profile(profile: dict, who: Principal) -> dict | None:
    if who.kind == "student":
        return None
    if who.has_role("admin", "super_admin") or profile.get("staff_code") == who.key:
        return profile
    return {k: v for k, v in profile.items() if k in STAFF_DIRECTORY}
