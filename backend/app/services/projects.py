# ruff: noqa: E501
"""Project and thesis tracking: a student proposes a topic to a guide (a teacher), the guide approves
or declines, both keep a progress log, the student submits a report link and the guide gives marks.
Only the student, the guide, the head of department, admins and the principal can see a project."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Project, ProjectUpdate, Staff, Student
from app.notify import service as notify
from app.security.principal import Principal
from app.services.qol import QolError

LIVE = ("proposed", "approved", "submitted")
OVERSEERS = ("hod", "principal", "vice_principal", "admin", "super_admin")


def _guide(session: Session, code: str) -> Staff:
    g = session.scalar(select(Staff).where(Staff.staff_code == (code or "").strip()))
    if g is None or g.staff_kind != "teacher" or g.status == "resigned":
        raise QolError("choose a teacher as the guide (use their staff code)")
    return g


def _d(session: Session, p: Project, full: bool = True) -> dict:
    s, g = session.get(Student, p.student_id), session.get(Staff, p.guide_staff_id)
    out = {"id": p.id, "title": p.title, "status": p.status, "student": s.full_name, "registration_no": s.registration_no, "guide": g.full_name, "guide_code": g.staff_code, "marks": p.marks, "report_link": p.report_link, "note": p.decision_note}
    if full:
        out["abstract"] = p.abstract
        out["log"] = [{"by": u.by_kind, "text": u.text, "at": u.created_at.isoformat() if u.created_at else None} for u in session.scalars(select(ProjectUpdate).where(ProjectUpdate.project_id == p.id).order_by(ProjectUpdate.id))]
    return out


def _load(session: Session, who: Principal, pid: int) -> Project:
    p = session.get(Project, pid)
    if p is None:
        raise QolError("not found")
    if who.kind == "student":
        if p.student_id != who.id:
            raise QolError("not found")
    elif who.kind == "staff":
        if p.guide_staff_id != who.id and not who.has_role(*OVERSEERS):
            raise QolError("not found")
    else:
        raise eng.NotAllowed("not allowed")
    return p


def propose(session: Session, who: Principal, title: str, abstract: str, guide_code: str) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    title, abstract = (title or "").strip(), (abstract or "").strip()
    if len(title) < 5:
        raise QolError("give the project a title")
    if len(abstract) < 30:
        raise QolError("describe the project in at least a couple of sentences")
    if session.scalar(select(Project.id).where(Project.student_id == who.id, Project.status.in_(LIVE))):
        raise QolError("you already have a project in progress")
    g = _guide(session, guide_code)
    p = Project(student_id=who.id, guide_staff_id=g.id, title=title[:140], abstract=abstract[:1200])
    session.add(p)
    session.flush()
    s = session.get(Student, who.id)
    notify.enqueue(session, ("staff", g.id), "section.update", {"what": "Project proposal", "status": "waiting for you", "note": f"{s.full_name}: {p.title}"}, dedupe=f"proj:{p.id}:new")
    audit.record(session, actor_kind="student", actor_key=s.registration_no, action="project.proposed", object_type="project", object_id=str(p.id), detail={})
    return _d(session, p)


def guides(session: Session, who: Principal) -> list[dict]:
    """Teachers of the student's own department, to choose a guide from."""
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    from app.models import Branch  # noqa: PLC0415

    s = session.get(Student, who.id)
    dept = session.scalar(select(Branch.department_id).where(Branch.id == s.branch_id))
    rows = session.scalars(select(Staff).where(Staff.staff_kind == "teacher", Staff.status == "active", Staff.department_id == dept).order_by(Staff.full_name))
    return [{"staff_code": g.staff_code, "name": g.full_name, "designation": g.designation} for g in rows]


def mine(session: Session, who: Principal) -> list[dict]:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    return [_d(session, p) for p in session.scalars(select(Project).where(Project.student_id == who.id).order_by(Project.id.desc()))]


def to_guide(session: Session, who: Principal) -> list[dict]:
    """Projects this teacher guides; overseers see everything still open."""
    if who.kind != "staff":
        raise eng.NotAllowed("not allowed")
    q = select(Project).order_by(Project.id.desc()).limit(200)
    if who.has_role(*OVERSEERS):
        q = q.where(Project.status.in_(LIVE))
    else:
        q = q.where(Project.guide_staff_id == who.id)
    return [_d(session, p, full=False) for p in session.scalars(q)]


def one(session: Session, who: Principal, pid: int) -> dict:
    return _d(session, _load(session, who, pid))


def _guide_only(who: Principal, p: Project) -> None:
    if who.kind != "staff" or p.guide_staff_id != who.id:
        raise eng.NotAllowed("only the guide can do this")


def decide(session: Session, who: Principal, pid: int, approve: bool, note: str | None) -> dict:
    p = _load(session, who, pid)
    _guide_only(who, p)
    if p.status != "proposed":
        raise QolError("this proposal has already been decided")
    note = (note or "").strip()
    if not approve and len(note) < 5:
        raise QolError("say what the student should change")
    p.status, p.decision_note = ("approved" if approve else "rejected"), note[:400] or None
    notify.enqueue(session, ("student", p.student_id), "section.update", {"what": "Project proposal", "status": p.status, "note": note[:200] or "You can start."}, dedupe=f"proj:{p.id}:{p.status}")
    audit.record(session, actor_kind="staff", actor_key=who.key, action=f"project.{p.status}", object_type="project", object_id=str(p.id), detail={})
    return _d(session, p)


def log(session: Session, who: Principal, pid: int, text: str) -> dict:
    p = _load(session, who, pid)
    if p.status not in ("approved", "submitted", "proposed"):
        raise QolError("this project is closed")
    text = (text or "").strip()
    if len(text) < 3:
        raise QolError("write something")
    if who.kind == "staff":
        _guide_only(who, p)
    session.add(ProjectUpdate(project_id=p.id, by_kind=who.kind, text=text[:600]))
    if who.kind == "staff":
        notify.enqueue(session, ("student", p.student_id), "section.update", {"what": "Project guide's comment", "status": "new", "note": text[:120]})
    session.flush()
    return _d(session, p)


def submit(session: Session, who: Principal, pid: int, link: str) -> dict:
    p = _load(session, who, pid)
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    if p.status != "approved":
        raise QolError("a project can be submitted once the guide has approved it")
    link = (link or "").strip()
    if not link.lower().startswith(("http://", "https://")) or len(link) < 10:
        raise QolError("give the link to your report (it must start with https://)")
    p.report_link, p.status = link[:300], "submitted"
    g = session.get(Staff, p.guide_staff_id)
    notify.enqueue(session, ("staff", g.id), "section.update", {"what": "Project report", "status": "submitted", "note": p.title}, dedupe=f"proj:{p.id}:sub")
    return _d(session, p)


def evaluate(session: Session, who: Principal, pid: int, marks: int, note: str | None) -> dict:
    p = _load(session, who, pid)
    _guide_only(who, p)
    if p.status != "submitted":
        raise QolError("the student has not submitted a report yet")
    if not 0 <= marks <= 100:
        raise QolError("marks are 0 to 100")
    p.marks, p.status, p.decision_note = marks, "evaluated", (note or "").strip()[:400] or None
    notify.enqueue(session, ("student", p.student_id), "section.update", {"what": "Project evaluated", "status": f"{marks}/100", "note": ""}, dedupe=f"proj:{p.id}:eval")
    audit.record(session, actor_kind="staff", actor_key=who.key, action="project.evaluated", object_type="project", object_id=str(p.id), detail={"marks": marks})
    return _d(session, p)


def withdraw(session: Session, who: Principal, pid: int) -> dict:
    p = _load(session, who, pid)
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    if p.status not in ("proposed", "approved"):
        raise QolError("this project can no longer be withdrawn")
    p.status = "withdrawn"
    return _d(session, p)
