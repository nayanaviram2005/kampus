# ruff: noqa: E501
"""Research: publications and patents, verified by the research cell."""

import csv
import io
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Department, Publication, Staff
from app.notify import service as notify
from app.security.principal import Principal
from app.services.qol import QolError

KINDS = ("journal", "conference", "patent", "book", "other")


def _cell(who: Principal) -> bool:
    return who.kind == "staff" and who.has_role("research", "principal", "vice_principal", "admin", "super_admin")


def add(session: Session, who: Principal, *, kind: str, title: str, venue: str, year: int, link: str | None) -> dict:
    if who.kind != "staff":
        raise eng.NotAllowed("staff only")
    title, venue = (title or "").strip(), (venue or "").strip()
    if kind not in KINDS or not title or not venue or not 1980 <= year <= date.today().year + 1:
        raise QolError("give a kind, a title, where it appeared and a sensible year")
    if link and not link.startswith(("http://", "https://")):
        raise QolError("the link must start with http:// or https://")
    if session.scalar(select(Publication.id).where(Publication.staff_id == who.id, Publication.title == title, Publication.year == year)):
        raise QolError("you have already recorded this")
    p = Publication(staff_id=who.id, kind=kind, title=title[:300], venue=venue[:200], year=year, link=link)
    session.add(p)
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="research.added", object_type="publication", object_id=str(p.id), detail={"kind": kind})
    return _d(session, p)


def _d(session: Session, p: Publication, by: bool = False) -> dict:
    out = {"id": p.id, "kind": p.kind, "title": p.title, "venue": p.venue, "year": p.year, "link": p.link, "status": p.status, "note": p.note}
    if by:
        s = session.get(Staff, p.staff_id)
        out.update(author=s.full_name, staff_code=s.staff_code)
    return out


def mine(session: Session, who: Principal) -> list[dict]:
    return [_d(session, p) for p in session.scalars(select(Publication).where(Publication.staff_id == who.id).order_by(Publication.year.desc(), Publication.id.desc()))]


def listing(session: Session, who: Principal, status: str | None = None, year: int | None = None) -> list[dict]:
    if not _cell(who):
        raise eng.NotAllowed("not allowed")
    q = select(Publication).order_by(Publication.year.desc(), Publication.id.desc()).limit(300)
    if status:
        q = q.where(Publication.status == status)
    if year:
        q = q.where(Publication.year == year)
    return [_d(session, p, by=True) for p in session.scalars(q)]


def decide(session: Session, who: Principal, pid: int, verify: bool, note: str = "") -> dict:
    if not _cell(who):
        raise eng.NotAllowed("not allowed")
    p = session.get(Publication, pid)
    if p is None or p.status != "submitted":
        raise QolError("not found")
    if p.staff_id == who.id:
        raise eng.NotAllowed("you cannot verify your own record")
    if not verify and not (note or "").strip():
        raise QolError("say why it is rejected")
    p.status, p.verified_by_staff_id, p.note = ("verified" if verify else "rejected"), who.id, (note or "").strip()[:300] or None
    notify.enqueue(session, ("staff", p.staff_id), "section.update", {"what": "Publication record", "status": p.status, "note": p.note or ""}, dedupe=f"pub:{p.id}:{p.status}")
    audit.record(session, actor_kind="staff", actor_key=who.key, action=f"research.{p.status}", object_type="publication", object_id=str(p.id), detail={})
    return _d(session, p, by=True)


def report_csv(session: Session, who: Principal, year: int | None = None) -> str:
    """Verified records only: what accreditation and annual reports use."""
    rows = listing(session, who, "verified", year)
    dept = {d.id: d.name for d in session.scalars(select(Department))}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["year", "kind", "title", "venue", "author", "department", "link"])
    for r in rows:
        s = session.scalar(select(Staff).where(Staff.staff_code == r["staff_code"]))
        w.writerow([r["year"], r["kind"], r["title"], r["venue"], r["author"], dept.get(s.department_id, ""), r["link"] or ""])
    return buf.getvalue()
