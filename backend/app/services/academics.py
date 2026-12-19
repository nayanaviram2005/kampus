# ruff: noqa: E501
"""Teaching set-up, attendance (marked or uploaded) and marks (entered, published, corrected)."""

import csv
import io
from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import (
    AttendanceMark,
    Branch,
    ClassSession,
    Component,
    LeaveApplication,
    Mark,
    Section,
    Staff,
    StaffRole,
    Student,
    Subject,
    Teaching,
)
from app.notify import service as notify
from app.security.principal import Principal

MIN_ATTENDANCE = 75  # per cent; below this a student may be barred from the exam
TERM = "current"


class AcademicsError(eng.EngineError):
    pass


# ------------------------------------------------------------ who may touch what


def _dept_of(session: Session, t: Teaching) -> int:
    return session.scalar(
        select(Branch.department_id)
        .join(Subject, Subject.branch_id == Branch.id)
        .where(Subject.id == t.subject_id)
    )


def may_teach(session: Session, who: Principal, t: Teaching) -> bool:
    """The faculty member who teaches it, that department's HoD, or the administration."""
    if who.kind != "staff":
        return False
    if who.has_role("admin", "super_admin") or t.faculty_staff_id == who.id:
        return True
    dept = _dept_of(session, t)
    return any(s.role == "hod" and s.department_id == dept for s in who.scopes)


def _teaching(session: Session, who: Principal, teaching_id: int) -> Teaching:
    t = session.get(Teaching, teaching_id)
    if t is None or not may_teach(session, who, t):
        raise eng.NotAllowed("not found")
    return t


def _roster(session: Session, section_id: int) -> list[Student]:
    return list(
        session.scalars(
            select(Student)
            .where(Student.section_id == section_id, Student.academic_status == "active")
            .order_by(Student.registration_no)
        )
    )


# ------------------------------------------------------------ set-up


def create_subject(
    session: Session, who: Principal, *, code: str, name: str, branch_id: int, semester: int,
    credits: int = 3,
) -> Subject:  # fmt: skip
    if not who.has_role("hod", "admin", "super_admin"):
        raise eng.NotAllowed("not allowed")
    br = session.get(Branch, branch_id)
    if br is None:
        raise AcademicsError("no such branch")
    if who.has_role("hod") and not who.has_role("admin", "super_admin"):
        if not any(s.role == "hod" and s.department_id == br.department_id for s in who.scopes):
            raise eng.NotAllowed("not allowed")
    code, name = code.strip().upper(), name.strip()
    if not (2 <= len(code) <= 12 and 3 <= len(name) <= 120 and 1 <= semester <= 8):
        raise AcademicsError("give a code, a name and a semester from 1 to 8")
    if session.scalar(
        select(Subject.id).where(Subject.branch_id == branch_id, Subject.code == code)
    ):
        raise AcademicsError("that subject code already exists for this branch")
    s = Subject(code=code, name=name, branch_id=branch_id, semester=semester, credits=credits)
    session.add(s)
    session.flush()
    return s


def assign_teaching(
    session: Session, who: Principal, *, subject_id: int, section_id: int, faculty_code: str
) -> Teaching:
    if not who.has_role("hod", "admin", "super_admin"):
        raise eng.NotAllowed("not allowed")
    subj, sec = session.get(Subject, subject_id), session.get(Section, section_id)
    fac = session.scalar(select(Staff).where(Staff.staff_code == faculty_code.upper()))
    if subj is None or sec is None or fac is None:
        raise AcademicsError("subject, section or faculty not found")
    if sec.branch_id != subj.branch_id:
        raise AcademicsError("the section belongs to a different branch")
    t = session.scalar(
        select(Teaching).where(
            Teaching.subject_id == subject_id,
            Teaching.section_id == section_id,
            Teaching.term == TERM,
        )
    )
    if t is None:
        t = Teaching(
            subject_id=subject_id, section_id=section_id, faculty_staff_id=fac.id, term=TERM
        )
        session.add(t)
    else:
        t.faculty_staff_id = fac.id
    session.flush()
    if not may_teach(session, who, t):
        raise eng.NotAllowed("not allowed")
    audit.record(
        session, actor_kind="staff", actor_key=who.key, action="academics.assign",
        object_type="teaching", object_id=t.id, detail={"faculty": fac.staff_code},
    )  # fmt: skip
    return t


def _tdict(session: Session, t: Teaching) -> dict:
    subj, sec = session.get(Subject, t.subject_id), session.get(Section, t.section_id)
    fac = session.get(Staff, t.faculty_staff_id)
    return {
        "id": t.id, "subject": subj.name, "code": subj.code, "semester": subj.semester,
        "section": f"{sec.admission_year}-{sec.label}", "branch_id": subj.branch_id,
        "faculty": fac.full_name, "faculty_code": fac.staff_code,
    }  # fmt: skip


def my_teachings(session: Session, who: Principal) -> list[dict]:
    stmt = select(Teaching).order_by(Teaching.id)
    if not who.has_role("admin", "super_admin"):
        mine = Teaching.faculty_staff_id == who.id
        hod_depts = [s.department_id for s in who.scopes if s.role == "hod"]
        if hod_depts:
            ids = (
                select(Subject.id)
                .join(Branch, Branch.id == Subject.branch_id)
                .where(Branch.department_id.in_(hod_depts))
            )
            mine = mine | Teaching.subject_id.in_(ids)
        stmt = stmt.where(mine)
    return [_tdict(session, t) for t in session.scalars(stmt.limit(300))]


# ------------------------------------------------------------ attendance


def _percent(present: int, held: int) -> float:
    return round(100 * present / held, 1) if held else 100.0


def standing(session: Session, student_id: int, teaching_id: int) -> tuple[int, int]:
    """(classes counted as attended, classes held). Approved leave counts as attended."""
    held = session.scalar(
        select(func.count())
        .select_from(AttendanceMark)
        .join(ClassSession, ClassSession.id == AttendanceMark.session_id)
        .where(ClassSession.teaching_id == teaching_id, AttendanceMark.student_id == student_id)
    )
    ok = session.scalar(
        select(func.count())
        .select_from(AttendanceMark)
        .join(ClassSession, ClassSession.id == AttendanceMark.session_id)
        .where(
            ClassSession.teaching_id == teaching_id,
            AttendanceMark.student_id == student_id,
            AttendanceMark.status.in_(("P", "L")),
        )
    )
    return ok or 0, held or 0


def mark_attendance(
    session: Session, who: Principal, teaching_id: int, day: date, period: int,
    statuses: dict[str, str], topic: str | None = None, *, default: str | None = None,
) -> dict:  # fmt: skip
    """`statuses` maps registration number to P, A or L. Anyone on the roll left out gets
    `default` (the usual "everyone present except these") or the call is refused."""
    t = _teaching(session, who, teaching_id)
    if day > date.today():
        raise AcademicsError("attendance cannot be marked for a future day")
    if (date.today() - day).days > 14 and not who.has_role("hod", "admin", "super_admin"):
        raise AcademicsError("attendance older than 14 days needs the HoD")
    if not 1 <= period <= 10:
        raise AcademicsError("period must be 1 to 10")
    roll = {s.registration_no: s for s in _roster(session, t.section_id)}
    unknown = [r for r in statuses if r not in roll]
    if unknown:
        raise AcademicsError(f"not in this class: {', '.join(unknown[:3])}")
    bad = [v for v in statuses.values() if v not in ("P", "A", "L")]
    if bad:
        raise AcademicsError("status must be P, A or L")
    full = dict(statuses)
    on_leave = set(
        session.scalars(select(LeaveApplication.student_id).where(LeaveApplication.day == day))
    )  # approved leave for that day counts as L unless the teacher says otherwise
    for reg in roll:
        if reg not in full:
            if default is None:
                raise AcademicsError(f"no status for {reg}")
            full[reg] = "L" if roll[reg].id in on_leave and default == "P" else default
    cs = session.scalar(
        select(ClassSession).where(
            ClassSession.teaching_id == t.id, ClassSession.day == day, ClassSession.period == period
        )
    )
    edited = cs is not None
    if cs is None:
        cs = ClassSession(teaching_id=t.id, day=day, period=period, logged_by_staff_id=who.id)
        session.add(cs)
        session.flush()
    if topic:
        cs.topic = topic.strip()[:160]
    before = {
        m.student_id: m.status
        for m in session.scalars(select(AttendanceMark).where(AttendanceMark.session_id == cs.id))
    }
    changed = 0
    for reg, st in full.items():
        sid = roll[reg].id
        if sid in before and before[sid] == st:
            continue
        if sid in before:
            session.get(AttendanceMark, (cs.id, sid)).status = st
        else:
            session.add(AttendanceMark(session_id=cs.id, student_id=sid, status=st))
        changed += 1
    session.flush()
    audit.record(
        session, actor_kind="staff", actor_key=who.key,
        action="attendance.correct" if edited else "attendance.mark",
        object_type="class_session", object_id=cs.id, detail={"changed": changed},
    )  # fmt: skip
    warned = _warn_low(session, t, [roll[r].id for r, st in full.items() if st == "A"])
    absent = sum(1 for v in full.values() if v == "A")
    return {"session_id": cs.id, "present": len(full) - absent, "absent": absent,
            "changed": changed, "warned": warned, "edited": edited}  # fmt: skip


def _warn_low(session: Session, t: Teaching, student_ids: list[int]) -> int:
    subj = session.get(Subject, t.subject_id)
    n = 0
    for sid in student_ids:
        ok, held = standing(session, sid, t.id)
        if held >= 5 and _percent(ok, held) < MIN_ATTENDANCE:
            n += notify.enqueue(
                session, ("student", sid), "attendance.low",
                {"subject": subj.name, "percent": _percent(ok, held)},
                dedupe=f"att:{t.id}:{sid}:{date.today().isocalendar()[:2]}",
            )  # fmt: skip
    return n


def parse_csv(raw: bytes, columns: tuple[str, ...]) -> list[dict]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise AcademicsError("the file must be UTF-8 text (save as CSV)") from None
    rd = csv.DictReader(io.StringIO(text))
    heads = {h.strip().lower(): h for h in (rd.fieldnames or [])}
    miss = [c for c in columns if c not in heads]
    if miss:
        raise AcademicsError(f"the file needs these columns: {', '.join(columns)}")
    rows = [{c: (row.get(heads[c]) or "").strip() for c in columns} for row in rd]
    if not rows or len(rows) > 500:
        raise AcademicsError("the file must have 1 to 500 rows")
    return rows


def attendance_from_csv(
    session: Session, who: Principal, teaching_id: int, day: date, period: int, raw: bytes
) -> dict:
    rows = parse_csv(raw, ("registration_no", "status"))
    statuses = {r["registration_no"]: r["status"].upper()[:1] for r in rows}
    return mark_attendance(session, who, teaching_id, day, period, statuses, default=None)


def roster_sheet(session: Session, who: Principal, teaching_id: int) -> dict:
    t = _teaching(session, who, teaching_id)
    rows = []
    for s in _roster(session, t.section_id):
        ok, held = standing(session, s.id, t.id)
        rows.append({"registration_no": s.registration_no, "name": s.full_name,
                     "attended": ok, "held": held, "percent": _percent(ok, held),
                     "short": held >= 5 and _percent(ok, held) < MIN_ATTENDANCE})  # fmt: skip
    return {**_tdict(session, t), "students": rows, "minimum": MIN_ATTENDANCE}


def my_attendance(session: Session, who: Principal) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    s = session.get(Student, who.id)
    out = []
    if s.section_id:
        for t in session.scalars(select(Teaching).where(Teaching.section_id == s.section_id)):
            ok, held = standing(session, s.id, t.id)
            subj = session.get(Subject, t.subject_id)
            pct = _percent(ok, held)
            need = 0
            while held and _percent(ok + need, held + need) < MIN_ATTENDANCE and need < 200:
                need += 1  # classes in a row you must attend to get back to the minimum
            absents = session.execute(
                select(ClassSession.day, ClassSession.period)
                .join(AttendanceMark, AttendanceMark.session_id == ClassSession.id)
                .where(ClassSession.teaching_id == t.id, AttendanceMark.student_id == s.id,
                       AttendanceMark.status == "A")
                .order_by(ClassSession.day.desc()).limit(20)
            ).all()  # fmt: skip
            out.append({"subject_id": subj.id, "subject": subj.name, "code": subj.code, "attended": ok, "held": held,
                        "percent": pct, "short": held > 0 and pct < MIN_ATTENDANCE,
                        "classes_to_recover": need if pct < MIN_ATTENDANCE else 0,
                        "absent_on": [{"day": d.isoformat(), "period": p} for d, p in absents]})  # fmt: skip
    total_ok = sum(x["attended"] for x in out)
    total_held = sum(x["held"] for x in out)
    return {"minimum": MIN_ATTENDANCE, "overall": _percent(total_ok, total_held), "subjects": out}


# ------------------------------------------------------------ marks


def add_component(
    session: Session, who: Principal, teaching_id: int, name: str, kind: str, max_marks: int
) -> Component:
    t = _teaching(session, who, teaching_id)
    name = name.strip()
    if (
        kind not in ("internal", "semester")
        or not 1 <= max_marks <= 200
        or not 2 <= len(name) <= 40
    ):
        raise AcademicsError("give a name, a kind (internal or semester) and maximum marks")
    if kind == "semester" and not who.has_role("hod", "admin", "super_admin"):
        raise eng.NotAllowed("semester marks are set up by the HoD")
    if session.scalar(
        select(Component.id).where(Component.teaching_id == t.id, Component.name == name)
    ):
        raise AcademicsError("this subject already has a component with that name")
    c = Component(teaching_id=t.id, name=name, kind=kind, max_marks=max_marks)
    session.add(c)
    session.flush()
    return c


def _component(session: Session, who: Principal, cid: int) -> tuple[Component, Teaching]:
    c = session.get(Component, cid)
    if c is None:
        raise eng.NotAllowed("not found")
    return c, _teaching(session, who, c.teaching_id)


def enter_marks(
    session: Session, who: Principal, cid: int, entries: dict[str, float | None],
    reason: str | None = None,
) -> dict:  # fmt: skip
    c, t = _component(session, who, cid)
    if c.kind == "semester" and not who.has_role("hod", "admin", "super_admin"):
        raise eng.NotAllowed("semester marks are entered by the HoD")
    published = c.status == "published"
    if published:
        if not who.has_role("hod", "principal", "admin", "super_admin"):
            raise eng.NotAllowed("published marks can only be corrected by the HoD")
        if not (reason or "").strip():
            raise AcademicsError("a correction to published marks needs a reason")
    roll = {s.registration_no: s for s in _roster(session, t.section_id)}
    for reg, v in entries.items():
        if reg not in roll:
            raise AcademicsError(f"not in this class: {reg}")
        if v is not None and not 0 <= v <= c.max_marks:
            raise AcademicsError(f"{reg}: marks must be between 0 and {c.max_marks}")
    changed = []
    for reg, v in entries.items():
        sid = roll[reg].id
        m = session.get(Mark, (c.id, sid))
        if m is None:
            session.add(Mark(component_id=c.id, student_id=sid, marks=v))
            changed.append((reg, None, v))
        elif (None if m.marks is None else float(m.marks)) != v:
            changed.append((reg, None if m.marks is None else float(m.marks), v))
            m.marks = v
    session.flush()
    if published and changed:
        audit.record(
            session, actor_kind="staff", actor_key=who.key, action="marks.correct",
            object_type="component", object_id=c.id,
            detail={"reason": reason, "changes": [list(x) for x in changed][:50]},
        )  # fmt: skip
        subj = session.get(Subject, t.subject_id)
        for reg, _, _ in changed:
            notify.enqueue(
                session, ("student", roll[reg].id), "marks.corrected",
                {"subject": subj.name, "component": c.name},
                dedupe=f"marks:{c.id}:{reg}:{datetime.now(UTC):%Y%m%d%H%M%S}",
            )  # fmt: skip
    return {"saved": len(entries), "changed": len(changed), "status": c.status}


def marks_from_csv(
    session: Session, who: Principal, cid: int, raw: bytes, reason: str | None
) -> dict:
    rows = parse_csv(raw, ("registration_no", "marks"))
    entries: dict[str, float | None] = {}
    for r in rows:
        v = r["marks"].strip().upper()
        if v in ("", "AB", "ABSENT"):
            entries[r["registration_no"]] = None
            continue
        try:
            entries[r["registration_no"]] = float(v)
        except ValueError:
            raise AcademicsError(
                f"{r['registration_no']}: '{r['marks']}' is not a number"
            ) from None
    return enter_marks(session, who, cid, entries, reason)


def publish(session: Session, who: Principal, cid: int) -> dict:
    c, t = _component(session, who, cid)
    if c.status == "published":
        raise AcademicsError("already published")
    if c.kind == "semester" and not who.has_role("hod", "principal", "admin", "super_admin"):
        raise eng.NotAllowed("semester marks are published by the HoD")
    roll = _roster(session, t.section_id)
    entered = {m.student_id for m in session.scalars(select(Mark).where(Mark.component_id == c.id))}
    missing = [s.registration_no for s in roll if s.id not in entered]
    if missing:
        raise AcademicsError(
            f"enter marks (or AB for absent) for everyone first: {', '.join(missing[:3])}..."
        )
    c.status, c.published_at = "published", datetime.now(UTC)
    subj = session.get(Subject, t.subject_id)
    for s in roll:
        notify.enqueue(
            session, ("student", s.id), "marks.published",
            {"subject": subj.name, "component": c.name}, dedupe=f"marks-pub:{c.id}:{s.id}",
        )  # fmt: skip
    audit.record(
        session, actor_kind="staff", actor_key=who.key, action="marks.publish",
        object_type="component", object_id=c.id,
    )  # fmt: skip
    session.flush()
    return {"status": "published", "students": len(roll)}


def component_sheet(session: Session, who: Principal, cid: int) -> dict:
    c, t = _component(session, who, cid)
    marks = {
        m.student_id: m.marks
        for m in session.scalars(select(Mark).where(Mark.component_id == c.id))
    }
    rows, vals = [], []
    for s in _roster(session, t.section_id):
        has = s.id in marks
        v = None if marks.get(s.id) is None else float(marks[s.id])
        if v is not None:
            vals.append(v)
        rows.append(
            {"registration_no": s.registration_no, "name": s.full_name, "entered": has, "marks": v}
        )
    return {"id": c.id, "name": c.name, "kind": c.kind, "max": c.max_marks, "status": c.status,
            "teaching": _tdict(session, t), "students": rows,
            "stats": {"count": len(vals), "avg": round(sum(vals) / len(vals), 1) if vals else None,
                      "min": min(vals) if vals else None, "max": max(vals) if vals else None}}  # fmt: skip


def components_for(session: Session, who: Principal, teaching_id: int) -> list[dict]:
    t = _teaching(session, who, teaching_id)
    return [
        {"id": c.id, "name": c.name, "kind": c.kind, "max": c.max_marks, "status": c.status}
        for c in session.scalars(
            select(Component).where(Component.teaching_id == t.id).order_by(Component.id)
        )
    ]


def my_marks(session: Session, who: Principal) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    s = session.get(Student, who.id)
    out = []
    if s.section_id:
        for t in session.scalars(select(Teaching).where(Teaching.section_id == s.section_id)):
            subj = session.get(Subject, t.subject_id)
            rows = session.execute(
                select(Component, Mark.marks)
                .join(Mark, (Mark.component_id == Component.id) & (Mark.student_id == s.id))
                .where(Component.teaching_id == t.id, Component.status == "published")
                .order_by(Component.id)
            ).all()
            comps = [{"name": c.name, "kind": c.kind, "max": c.max_marks,
                      "marks": None if m is None else float(m), "absent": m is None} for c, m in rows]  # fmt: skip
            internal = [x for x in comps if x["kind"] == "internal" and not x["absent"]]
            out.append({"subject_id": subj.id, "subject": subj.name, "code": subj.code, "credits": subj.credits,
                        "semester": subj.semester, "components": comps,
                        "internal_total": sum(x["marks"] for x in internal),
                        "internal_max": sum(x["max"] for x in internal)})  # fmt: skip
    return {"subjects": out}


# ------------------------------------------------------------ logs and set-up lists


def session_log(session: Session, who: Principal, teaching_id: int) -> list[dict]:
    """The attendance register as a log: every class held, who logged it, how many were absent."""
    t = _teaching(session, who, teaching_id)
    rows = session.execute(
        select(
            ClassSession,
            Staff.full_name,
            func.count().filter(AttendanceMark.status == "A"),
            func.count(AttendanceMark.student_id),
        )
        .join(Staff, Staff.id == ClassSession.logged_by_staff_id)
        .outerjoin(AttendanceMark, AttendanceMark.session_id == ClassSession.id)
        .where(ClassSession.teaching_id == t.id)
        .group_by(ClassSession.id, Staff.full_name)
        .order_by(ClassSession.day.desc(), ClassSession.period.desc())
        .limit(120)
    ).all()
    return [
        {"id": c.id, "day": c.day.isoformat(), "period": c.period, "topic": c.topic,
         "logged_by": by, "absent": a, "total": n}
        for c, by, a, n in rows
    ]  # fmt: skip


def setup_lists(session: Session, who: Principal) -> dict:
    """What the set-up screen needs: branches, sections, faculty, subjects of the HoD's department."""
    if not who.has_role("hod", "admin", "super_admin"):
        raise eng.NotAllowed("not allowed")
    depts = None
    if not who.has_role("admin", "super_admin"):
        depts = [s.department_id for s in who.scopes if s.role == "hod"]
    b = select(Branch).order_by(Branch.name)
    if depts is not None:
        b = b.where(Branch.department_id.in_(depts))
    branches = session.scalars(b).all()
    ids = [x.id for x in branches]
    sections = session.scalars(select(Section).where(Section.branch_id.in_(ids))).all()
    subjects = session.scalars(select(Subject).where(Subject.branch_id.in_(ids))).all()
    fac = (
        select(Staff)
        .join(StaffRole, StaffRole.staff_id == Staff.id)
        .where(StaffRole.role.in_(("faculty", "hod")))
    )
    if depts is not None:
        fac = fac.where(StaffRole.department_id.in_(depts))
    faculty = session.scalars(fac.distinct().order_by(Staff.full_name)).all()
    return {
        "branches": [{"id": x.id, "name": x.name} for x in branches],
        "sections": [{"id": s.id, "branch_id": s.branch_id,
                      "label": f"{s.admission_year}-{s.label}"} for s in sections],
        "subjects": [{"id": s.id, "code": s.code, "name": s.name, "branch_id": s.branch_id,
                      "semester": s.semester} for s in subjects],
        "faculty": [{"code": f.staff_code, "name": f.full_name} for f in faculty],
    }  # fmt: skip
