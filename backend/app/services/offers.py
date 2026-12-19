# ruff: noqa: E501
"""Placement offers and statistics. The placement cell records the package for a selected student; the
student accepts or declines; the cell and the Principal read the numbers (placed, highest, average,
median) per branch, the figures an accreditation report needs. Individual packages are not shown to
other students."""

import csv
import io
import statistics

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Branch, Opportunity, OpportunityApplication, PlacementOffer, Student
from app.notify import service as notify
from app.security.principal import Principal
from app.services.qol import QolError

CELL = ("placement", "principal", "vice_principal", "admin", "super_admin")


def _cell(who: Principal) -> None:
    if who.kind != "staff" or not who.has_role(*CELL):
        raise eng.NotAllowed("not allowed")


def _d(session: Session, o: PlacementOffer) -> dict:
    opp = session.get(Opportunity, o.opportunity_id)
    s = session.get(Student, o.student_id)
    return {"id": o.id, "company": opp.company, "role": o.role, "ctc": o.ctc, "lpa": round(o.ctc / 100000, 2), "status": o.status, "registration_no": s.registration_no, "name": s.full_name}


def record(session: Session, who: Principal, opp_id: int, registration_no: str, role: str, ctc: int) -> dict:
    _cell(who)
    opp = session.get(Opportunity, opp_id)
    s = session.scalar(select(Student).where(Student.registration_no == (registration_no or "").strip()))
    if opp is None or s is None or opp.kind != "placement":
        raise QolError("not found")
    app = session.get(OpportunityApplication, (opp.id, s.id))
    if app is None or app.status != "selected":
        raise QolError("an offer can be recorded only for a student who is marked selected")
    if not (role or "").strip():
        raise QolError("give the job role")
    if not 100_000 <= ctc <= 100_000_000:
        raise QolError("the yearly package must be between Rs 1 lakh and Rs 10 crore")
    if session.scalar(select(PlacementOffer.id).where(PlacementOffer.opportunity_id == opp.id, PlacementOffer.student_id == s.id)):
        raise QolError("an offer is already recorded for this student")
    o = PlacementOffer(opportunity_id=opp.id, student_id=s.id, role=role.strip()[:100], ctc=ctc, recorded_by_staff_id=who.id)
    session.add(o)
    session.flush()
    notify.enqueue(session, ("student", s.id), "section.update", {"what": f"Offer from {opp.company}", "status": "recorded", "note": "Open Placement to accept or decline."}, dedupe=f"offer:{o.id}")
    audit.record(session, actor_kind="staff", actor_key=who.key, action="placement.offer", object_type="placement_offer", object_id=str(o.id), detail={})
    return _d(session, o)


def mine(session: Session, who: Principal) -> list[dict]:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    return [_d(session, o) for o in session.scalars(select(PlacementOffer).where(PlacementOffer.student_id == who.id).order_by(PlacementOffer.id.desc()))]


def answer(session: Session, who: Principal, oid: int, accept: bool) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    o = session.get(PlacementOffer, oid)
    if o is None or o.student_id != who.id:
        raise QolError("not found")
    if o.status != "offered":
        raise QolError(f"you have already {o.status} this offer")
    o.status = "accepted" if accept else "declined"
    audit.record(session, actor_kind="student", actor_key=session.get(Student, who.id).registration_no, action=f"placement.offer.{o.status}", object_type="placement_offer", object_id=str(o.id), detail={})
    return _d(session, o)


def stats(session: Session, who: Principal) -> dict:
    """Placed means an accepted offer. Packages are in lakh a year."""
    _cell(who)
    rows = session.execute(select(PlacementOffer, Student, Branch).join(Student, Student.id == PlacementOffer.student_id).join(Branch, Branch.id == Student.branch_id).where(PlacementOffer.status == "accepted")).all()
    by: dict[str, list[int]] = {}
    people: dict[str, set[int]] = {}
    for o, s, b in rows:
        by.setdefault(b.code, []).append(o.ctc)
        people.setdefault(b.code, set()).add(s.id)

    def summary(vals: list[int], n: int) -> dict:
        lakh = [v / 100000 for v in vals]
        return {"placed": n, "offers": len(vals), "highest": round(max(lakh), 2) if lakh else 0, "average": round(sum(lakh) / len(lakh), 2) if lakh else 0, "median": round(statistics.median(lakh), 2) if lakh else 0}

    allv = [v for vals in by.values() for v in vals]
    allp = set().union(*people.values()) if people else set()
    return {"overall": summary(allv, len(allp)), "branches": {code: summary(vals, len(people[code])) for code, vals in sorted(by.items())}}


def report_csv(session: Session, who: Principal) -> str:
    _cell(who)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["registration_no", "name", "company", "role", "ctc_rupees", "status"])
    for o in session.scalars(select(PlacementOffer).order_by(PlacementOffer.id)):
        d = _d(session, o)
        w.writerow([d["registration_no"], d["name"], d["company"], d["role"], d["ctc"], d["status"]])
    return out.getvalue()
