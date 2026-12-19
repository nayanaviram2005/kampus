# ruff: noqa: E501
"""Quality of life: the digital ID card, the documents wallet, search, section notices."""

from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import sections as sec
from app.engine import audit
from app.engine import requests as eng
from app.models import (
    Book,
    Club,
    ExamRegistration,
    ExamSchedule,
    Opportunity,
    Request,
    SectionNote,
    Staff,
    Student,
)
from app.security import qr
from app.security.principal import Principal
from app.services import fees


class QolError(eng.EngineError):
    pass


# ---------------------------------------------------------------- the digital ID card


def id_card(session: Session, who: Principal) -> dict:
    if who.kind == "student":
        s = session.get(Student, who.id)
        return {
            "kind": "student", "name": s.full_name, "key": s.registration_no, "photo_url": s.photo_url,
            "line1": s.branch.name if s.branch else "", "line2": s.residence_type.replace("_", " "),
            "blood_group": s.blood_group, "status": s.academic_status,
            "code": qr.issue_idcard("student", s.registration_no),
        }  # fmt: skip
    m = session.get(Staff, who.id)
    return {
        "kind": "staff", "name": m.full_name, "key": m.staff_code, "photo_url": m.photo_url,
        "line1": m.designation or "", "line2": ", ".join(sorted(who.roles)),
        "blood_group": None, "status": m.status, "code": qr.issue_idcard("staff", m.staff_code),
    }  # fmt: skip


def verify_id(session: Session, who: Principal, code: str) -> dict:
    """A guard, a librarian or the mess scans a card. Says who it is and whether they are in good standing."""
    if who.kind != "staff":
        raise eng.NotAllowed("staff only")
    try:
        kind, key = qr.verify_idcard(code)
    except qr.BadToken:
        return {"valid": False, "reason": "This code is not genuine."}
    if kind == "student":
        s = session.scalar(select(Student).where(Student.registration_no == key))
        if s is None:
            return {"valid": False, "reason": "No such student."}
        flag = None if s.academic_status == "active" else s.academic_status
        out = {"valid": flag is None, "kind": "student", "name": s.full_name, "key": key, "photo_url": s.photo_url, "line1": s.branch.name if s.branch else "", "flag": flag}
    else:
        m = session.scalar(select(Staff).where(Staff.staff_code == key))
        if m is None:
            return {"valid": False, "reason": "No such staff member."}
        flag = None if m.status == "active" else m.status
        out = {"valid": flag is None, "kind": "staff", "name": m.full_name, "key": key, "photo_url": m.photo_url, "line1": m.designation or "", "flag": flag}
    audit.record(session, actor_kind=who.kind, actor_key=who.key, action="idcard.scanned", object_type=kind, object_id=key, detail={})
    return out


# ---------------------------------------------------------------- the documents wallet


def wallet(session: Session, who: Principal) -> dict:
    """Everything a student may need to show: receipts, hall tickets, issued certificates."""
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    tickets = session.execute(
        select(ExamSchedule.id, ExamSchedule.name)
        .join(ExamRegistration, ExamRegistration.exam_id == ExamSchedule.id)
        .where(ExamRegistration.student_id == who.id, ExamRegistration.status == "registered")
        .order_by(ExamSchedule.id.desc())
    ).all()
    certs = session.scalars(
        select(Request).where(Request.kind == "certificate", Request.requester_student_id == who.id, Request.status == "issued")
        .order_by(Request.id.desc())
    ).all()  # fmt: skip
    return {
        "receipts": [{"title": r["head"], "sub": f"{r['receipt_no']} · Rs {r['amount']}", "when": r["paid_at"], "open": f"/api/receipts/{r['receipt_no']}/pdf", "pdf": True} for r in fees.receipts_for(session, who.id, 100) if r["status"] == "recorded"],
        "tickets": [{"title": n, "sub": "Hall ticket", "open": f"/exams/{i}/ticket", "pdf": False} for i, n in tickets],
        "certificates": [{"title": (c.payload or {}).get("type", "Certificate").replace("_", " ").title(), "sub": c.reference, "when": c.closed_at.isoformat() if c.closed_at else None, "open": f"/api/certificates/{c.reference}/pdf", "pdf": True} for c in certs],
    }  # fmt: skip


# ---------------------------------------------------------------- search


def search(session: Session, who: Principal, q: str) -> dict:
    q = (q or "").strip()
    if len(q) < 2:
        return {"query": q, "groups": []}
    like = f"%{q}%"
    kind = "staff" if who.kind == "staff" else "student"
    groups: list[dict] = []

    def add(title: str, items: list[dict]) -> None:
        if items:
            groups.append({"title": title, "items": items[:8]})

    ql = q.lower()
    add("Sections", [
        {"title": v["name"], "sub": v["blurb"], "to": f"/section/{k}"}
        for k, v in sec.SECTIONS.items() if ql in v["name"].lower() or ql in v["blurb"].lower()
    ])  # fmt: skip
    add("Things you can ask for", [
        {"title": c["label"], "sub": f"{sec.SECTIONS[c['section']]['name']}: {c['blurb']}", "to": f"/section/{c['section']}"}
        for c in sec.CATALOG.values()
        if c.get("for", "student") in (kind, "both") and (ql in c["label"].lower() or ql in c["blurb"].lower())
    ])  # fmt: skip
    add("Books", [
        {"title": b.title, "sub": f"{b.author} · shelf {b.shelf or '-'}", "to": "/library"}
        for b in session.scalars(select(Book).where(or_(Book.title.ilike(like), Book.author.ilike(like))).limit(8))
    ])  # fmt: skip
    add("Clubs", [
        {"title": c.name, "sub": c.category, "to": "/clubs"}
        for c in session.scalars(select(Club).where(Club.active, or_(Club.name.ilike(like), Club.description.ilike(like))).limit(8))
    ])  # fmt: skip
    add("Placements and internships", [
        {"title": f"{o.company}: {o.title}", "sub": o.kind, "to": "/placements"}
        for o in session.scalars(select(Opportunity).where(Opportunity.status == "open", or_(Opportunity.company.ilike(like), Opportunity.title.ilike(like))).limit(8))
    ])  # fmt: skip
    add("Staff directory", [
        {"title": m.full_name, "sub": m.designation or m.staff_code, "to": None}
        for m in session.scalars(select(Staff).where(Staff.status == "active", or_(Staff.full_name.ilike(like), Staff.designation.ilike(like))).order_by(Staff.full_name).limit(8))
    ])  # fmt: skip
    return {"query": q, "groups": groups}


# ---------------------------------------------------------------- section notices


def section_notices(session: Session, key: str, limit: int = 5) -> list[dict]:
    rows = session.scalars(select(SectionNote).where(SectionNote.section == key).order_by(SectionNote.id.desc()).limit(limit))
    return [{"id": n.id, "title": n.title, "body": n.body, "at": n.posted_at.isoformat()} for n in rows]


def post_notice(session: Session, who: Principal, key: str, title: str, body: str) -> dict:
    if key not in sec.SECTIONS or not sec.works_in(who, key):
        raise eng.NotAllowed("not allowed")
    title, body = (title or "").strip(), (body or "").strip()
    if not title or not body:
        raise QolError("write a title and the message")
    n = SectionNote(section=key, title=title[:120], body=body[:2000], posted_by_staff_id=who.id, posted_at=datetime.now(UTC))
    session.add(n)
    session.flush()
    audit.record(session, actor_kind=who.kind, actor_key=who.key, action="section.notice", object_type="section", object_id=key, detail={"title": title[:80]})
    return {"id": n.id, "title": n.title, "body": n.body, "at": n.posted_at.isoformat()}
