# ruff: noqa: E501
"""Placement, internship and workshop notices with applications."""

import csv
import io
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.ids.academic import AcademicCalendar, academic_year_start
from app.models import Branch, Opportunity, OpportunityApplication, Section, Student
from app.notify import service as notify
from app.security.principal import Principal

KINDS = ("placement", "internship", "workshop")


class PlacementError(eng.EngineError):
    pass


def _may_post(who: Principal) -> bool:
    return who.kind == "staff" and who.has_role(
        "hod", "placement", "principal", "vice_principal", "admin", "super_admin"
    )


def _own_branches(session: Session, who: Principal) -> set[str] | None:
    """None = every branch; a HoD is limited to their department's."""
    if who.has_role("principal", "vice_principal", "admin", "super_admin", "placement"):
        return None
    depts = [s.department_id for s in who.scopes if s.role == "hod"]
    return set(session.scalars(select(Branch.code).where(Branch.department_id.in_(depts))))


def year_of(session: Session, s: Student) -> int:
    sec = session.get(Section, s.section_id) if s.section_id else None
    if sec is None:
        return 1
    return (
        academic_year_start(datetime.now(UTC).date(), AcademicCalendar()) - sec.admission_year + 1
    )


def create(session: Session, who: Principal, *, kind: str, company: str, title: str, description: str, branch_codes: list[str], min_year: int,
           deadline: datetime | None, apply_url: str | None) -> Opportunity:  # fmt: skip
    if not _may_post(who):
        raise eng.NotAllowed("not allowed")
    if (
        kind not in KINDS
        or not 2 <= len(company.strip()) <= 100
        or not 4 <= len(title.strip()) <= 140
    ):
        raise PlacementError("give a kind, a company or organiser and a title")
    if apply_url and not apply_url.lower().startswith(("http://", "https://")):
        raise PlacementError("the link must start with http:// or https://")
    allowed = _own_branches(session, who)
    known = set(session.scalars(select(Branch.code)))
    codes = sorted({c.strip().upper() for c in branch_codes if c.strip()})
    if set(codes) - known:
        raise PlacementError("unknown branch code")
    if allowed is not None and (not codes or set(codes) - allowed):
        raise PlacementError("a HoD can post only for their own department's branches")
    if not 1 <= min_year <= 4:
        raise PlacementError("year must be 1 to 4")
    o = Opportunity(kind=kind, company=company.strip(), title=title.strip(), description=(description or "").strip()[:4000], branch_codes=codes,
                    min_year=min_year, deadline=deadline, apply_url=(apply_url or "").strip() or None, created_by_staff_id=who.id)  # fmt: skip
    session.add(o)
    session.flush()
    for s in _audience(session, o):
        notify.enqueue(session, ("student", s.id), "placement.new", {"kind": kind, "company": o.company[:60], "title": o.title[:80]}, dedupe=f"opp:{o.id}:{s.id}")  # fmt: skip
    audit.record(session, actor_kind="staff", actor_key=who.key, action="placement.post", object_type="opportunity", object_id=o.id)  # fmt: skip
    return o


def _audience(session: Session, o: Opportunity) -> list[Student]:
    stmt = select(Student).where(Student.academic_status == "active")
    if o.branch_codes:
        stmt = stmt.where(
            Student.branch_id.in_(select(Branch.id).where(Branch.code.in_(o.branch_codes)))
        )
    return [s for s in session.scalars(stmt) if year_of(session, s) >= o.min_year]


def _dict(session: Session, o: Opportunity, who: Principal) -> dict:
    now = datetime.now(UTC)
    closed = o.status == "closed" or (o.deadline is not None and o.deadline < now)
    d = {"id": o.id, "kind": o.kind, "company": o.company, "title": o.title, "description": o.description, "branches": o.branch_codes,
         "min_year": o.min_year, "deadline": o.deadline.isoformat() if o.deadline else None, "apply_url": o.apply_url, "closed": closed,
         "applicants": session.scalar(select(func.count()).select_from(OpportunityApplication).where(OpportunityApplication.opportunity_id == o.id, OpportunityApplication.status != "withdrawn")) or 0}  # fmt: skip
    if who.kind == "student":
        a = session.get(OpportunityApplication, (o.id, who.id))
        d["mine"] = {"status": a.status, "note": a.note} if a else None
    return d


def listing(session: Session, who: Principal) -> list[dict]:
    rows = session.scalars(select(Opportunity).order_by(Opportunity.id.desc()).limit(80)).all()
    if who.kind == "student":
        s = session.get(Student, who.id)
        yr, code = year_of(session, s), s.branch.code
        rows = [
            o for o in rows if (not o.branch_codes or code in o.branch_codes) and yr >= o.min_year
        ]
    elif not _may_post(who):
        raise eng.NotAllowed("not allowed")
    else:
        own = _own_branches(session, who)
        rows = [o for o in rows if own is None or not o.branch_codes or set(o.branch_codes) & own]
    return [_dict(session, o, who) for o in rows]


def apply(session: Session, who: Principal, opp_id: int, note: str) -> OpportunityApplication:
    o = session.get(Opportunity, opp_id)
    if who.kind != "student" or o is None:
        raise eng.NotAllowed("not found")
    s = session.get(Student, who.id)
    if (
        s.academic_status != "active"
        or (o.branch_codes and s.branch.code not in o.branch_codes)
        or year_of(session, s) < o.min_year
    ):
        raise eng.NotAllowed("not found")
    if o.status == "closed" or (o.deadline is not None and o.deadline < datetime.now(UTC)):
        raise PlacementError("applications are closed")
    a = session.get(OpportunityApplication, (o.id, s.id))
    if a is not None and a.status in ("selected", "rejected"):
        raise PlacementError("a decision has been made")
    if a is None:
        a = OpportunityApplication(
            opportunity_id=o.id, student_id=s.id, note=(note or "").strip()[:500], status="applied"
        )
        session.add(a)
    else:
        a.note, a.status = (note or "").strip()[:500], "applied"
    session.flush()
    return a


def withdraw(session: Session, who: Principal, opp_id: int) -> None:
    a = session.get(OpportunityApplication, (opp_id, who.id)) if who.kind == "student" else None
    if a is None or a.status in ("selected", "rejected"):
        raise PlacementError("nothing to withdraw")
    a.status = "withdrawn"
    session.flush()


def _own(session: Session, who: Principal, opp_id: int) -> Opportunity:
    o = session.get(Opportunity, opp_id)
    if (
        o is None
        or not _may_post(who)
        or not (
            o.created_by_staff_id == who.id
            or who.has_role("admin", "super_admin", "principal", "vice_principal", "placement")
        )
    ):
        raise eng.NotAllowed("not found")
    return o


def close(session: Session, who: Principal, opp_id: int) -> None:
    _own(session, who, opp_id).status = "closed"
    session.flush()


def applicants(session: Session, who: Principal, opp_id: int) -> dict:
    o = _own(session, who, opp_id)
    rows = session.execute(select(OpportunityApplication, Student).join(Student, Student.id == OpportunityApplication.student_id)
                           .where(OpportunityApplication.opportunity_id == o.id, OpportunityApplication.status != "withdrawn").order_by(Student.registration_no)).all()  # fmt: skip
    from app.services import placement_profile

    prof = placement_profile.for_students(session, [s.id for _, s in rows])
    return {"opportunity": {"id": o.id, "title": o.title, "company": o.company},
            "items": [{"registration_no": s.registration_no, "name": s.full_name, "branch": s.branch.name, "year": year_of(session, s),
                       "mobile": s.mobile, "email": s.college_email, "note": a.note, "status": a.status,
                       "skills": prof.get(s.id, {}).get("skills", []), "resume_link": prof.get(s.id, {}).get("resume_link"),
                       "github": prof.get(s.id, {}).get("github"), "linkedin": prof.get(s.id, {}).get("linkedin")} for a, s in rows]}  # fmt: skip


def decide(
    session: Session, who: Principal, opp_id: int, registration_no: str, status: str
) -> None:
    o = _own(session, who, opp_id)
    s = session.scalar(select(Student).where(Student.registration_no == registration_no))
    a = session.get(OpportunityApplication, (o.id, s.id)) if s else None
    if (
        a is None
        or a.status == "withdrawn"
        or status not in ("shortlisted", "selected", "rejected")
    ):
        raise PlacementError("nothing to decide")
    a.status = status
    notify.enqueue(session, ("student", s.id), "placement.decision", {"company": o.company[:60], "result": status}, dedupe=f"opp-dec:{o.id}:{s.id}:{status}")  # fmt: skip
    session.flush()


def applicants_csv(session: Session, who: Principal, opp_id: int) -> str:
    data = applicants(session, who, opp_id)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["registration_no", "name", "branch", "year", "mobile", "email", "status", "note"])
    for i in data["items"]:
        w.writerow(
            [
                i[k]
                for k in (
                    "registration_no",
                    "name",
                    "branch",
                    "year",
                    "mobile",
                    "email",
                    "status",
                    "note",
                )
            ]
        )
    return out.getvalue()
