# ruff: noqa: E501
"""Examination section: backlog subjects, back-paper registration and rechecks.

Everything is per subject and per subject code. The fees come from the charge table (Rs 200 a back
paper, Rs 500 a recheck, Rs 560 a recheck with photocopy, until the administration changes them).
A registration or a recheck request is not complete until its charge is paid at Accounts; the
payment brings the student back here, with the registration confirmed.
"""

import csv
import io
from collections import defaultdict
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import (
    BackItem,
    BacklogSubject,
    BackRegistration,
    ExamWindow,
    RecheckRequest,
    SectionCharge,
    Student,
)
from app.notify import service as notify
from app.notify.service import channels_for as _channels_for
from app.security.principal import Principal
from app.services import charges, exams

STAFF = ("exam_cell", "hod", "principal", "vice_principal", "admin", "super_admin")
RETURN_BACKS = "/exams/backs"
RETURN_RECHECK = "/exams/recheck"


class BackError(eng.EngineError):
    pass


def _staff(who: Principal) -> None:
    if who.kind != "staff" or not who.has_role(*STAFF):
        raise eng.NotAllowed("the Examination section only")


def _channels(student: Student) -> tuple[str, ...]:
    return _channels_for(student)


def _me(student: Student) -> Principal:
    return Principal(kind="student", id=student.id, key=student.registration_no)


# ---------------------------------------------------------------- backlog subjects


def sync_backlogs(session: Session, student: Student) -> None:
    """Add every failed subject from the published results. Safe to run again and again."""
    res = exams.my_results(session, _me(student))
    have = {
        b.subject_code: b
        for b in session.scalars(select(BacklogSubject).where(BacklogSubject.student_id == student.id))
    }
    for sem in res["semesters"]:
        for sub in sem["subjects"]:
            if sub["grade"] == "F" and sub["code"] not in have:
                session.add(
                    BacklogSubject(
                        student_id=student.id, subject_code=sub["code"], subject_name=sub["subject"],
                        semester=sem["semester"], attempts=1, source="result",
                    )
                )
    session.flush()
    pending = session.scalars(
        select(BacklogSubject).where(
            BacklogSubject.student_id == student.id, BacklogSubject.status == "pending"
        )
    ).all()
    student.backlog_count = len(pending)


def _backlog_dict(b: BacklogSubject) -> dict:
    return {
        "code": b.subject_code, "name": b.subject_name, "semester": b.semester,
        "attempts": b.attempts, "status": b.status, "source": b.source,
    }  # fmt: skip


def add_backlog(
    session: Session, who: Principal, registration_no: str, code: str, name: str, semester: int
) -> BacklogSubject:
    """The section records a failed subject straight from the official result."""
    _staff(who)
    s = session.scalar(select(Student).where(Student.registration_no == registration_no))
    code, name = code.strip().upper(), name.strip()
    if s is None:
        raise BackError("no such student")
    if not code or not name or not 1 <= semester <= 8:
        raise BackError("enter the subject code, its name and a semester from 1 to 8")
    row = session.scalar(
        select(BacklogSubject).where(
            BacklogSubject.student_id == s.id, BacklogSubject.subject_code == code
        )
    )
    if row is None:
        row = BacklogSubject(
            student_id=s.id, subject_code=code, subject_name=name, semester=semester,
            source="entered",
        )  # fmt: skip
        session.add(row)
    else:
        row.status, row.cleared_on = "pending", None
    session.flush()
    sync_backlogs(session, s)
    audit.record(
        session, actor_kind=who.kind, actor_key=who.key, action="backlog.added",
        object_type="student", object_id=s.registration_no, detail={"code": code},
    )  # fmt: skip
    return row


def my_backlogs(session: Session, student: Student) -> list[dict]:
    sync_backlogs(session, student)
    rows = session.scalars(
        select(BacklogSubject)
        .where(BacklogSubject.student_id == student.id, BacklogSubject.status == "pending")
        .order_by(BacklogSubject.semester, BacklogSubject.subject_code)
    )
    return [_backlog_dict(b) for b in rows]


# ---------------------------------------------------------------- windows


def open_window(
    session: Session, who: Principal, *, kind: str, title: str, academic_year: str,
    opens_on: date, closes_on: date, exam_starts_on: date | None = None, max_subjects: int = 10,
) -> ExamWindow:  # fmt: skip
    _staff(who)
    if kind not in ("back", "recheck"):
        raise BackError("a window is for back papers or for rechecks")
    if not title.strip():
        raise BackError("give the window a title")
    if closes_on < opens_on:
        raise BackError("the closing date is before the opening date")
    w = ExamWindow(
        kind=kind, title=title.strip(), academic_year=academic_year, opens_on=opens_on,
        closes_on=closes_on, exam_starts_on=exam_starts_on, max_subjects=max(1, max_subjects),
        created_by_staff_id=who.id,
    )  # fmt: skip
    session.add(w)
    session.flush()
    audit.record(
        session, actor_kind=who.kind, actor_key=who.key, action="exam_window.opened",
        object_type="exam_window", object_id=str(w.id), detail={"kind": kind, "title": title},
    )  # fmt: skip
    return w


def close_window(session: Session, who: Principal, window_id: int) -> ExamWindow:
    _staff(who)
    w = session.get(ExamWindow, window_id)
    if w is None:
        raise BackError("no such window")
    w.status = "closed"
    return w


def _window_dict(w: ExamWindow, today: date | None = None) -> dict:
    today = today or datetime.now(UTC).date()
    live = w.status == "open" and w.opens_on <= today <= w.closes_on
    return {
        "id": w.id, "kind": w.kind, "title": w.title, "academic_year": w.academic_year,
        "opens_on": w.opens_on.isoformat(), "closes_on": w.closes_on.isoformat(),
        "exam_starts_on": w.exam_starts_on.isoformat() if w.exam_starts_on else None,
        "max_subjects": w.max_subjects, "status": w.status, "taking": live,
    }  # fmt: skip


def windows(session: Session, kind: str | None = None, only_live: bool = False) -> list[dict]:
    stmt = select(ExamWindow).order_by(ExamWindow.closes_on.desc(), ExamWindow.id.desc())
    if kind:
        stmt = stmt.where(ExamWindow.kind == kind)
    out = [_window_dict(w) for w in session.scalars(stmt)]
    return [w for w in out if w["taking"]] if only_live else out


def _live_window(session: Session, window_id: int, kind: str, today: date | None = None) -> ExamWindow:
    w = session.get(ExamWindow, window_id)
    today = today or datetime.now(UTC).date()
    if w is None or w.kind != kind:
        raise BackError("no such window")
    if w.status != "open" or not w.opens_on <= today <= w.closes_on:
        raise BackError(f"this window is not taking requests ({w.opens_on} to {w.closes_on})")
    return w


# ---------------------------------------------------------------- back-paper registration


def _items(session: Session, reg: BackRegistration) -> list[BackItem]:
    return list(session.scalars(select(BackItem).where(BackItem.registration_id == reg.id).order_by(BackItem.subject_code)))


def _reg_dict(session: Session, reg: BackRegistration) -> dict:
    ch = session.get(SectionCharge, reg.charge_id) if reg.charge_id else None
    w = session.get(ExamWindow, reg.window_id)
    return {
        "id": reg.id, "window": w.title, "window_id": w.id, "status": reg.status, "total": reg.total,
        "exam_starts_on": w.exam_starts_on.isoformat() if w.exam_starts_on else None,
        "charge_id": reg.charge_id, "charge_status": ch.status if ch else None,
        "items": [
            {"code": i.subject_code, "name": i.subject_name, "semester": i.semester,
             "fee": i.fee, "attempt": i.attempt, "result": i.result}
            for i in _items(session, reg)
        ],
    }  # fmt: skip


def register_backs(
    session: Session, student: Student, window_id: int, codes: list[str], today: date | None = None
) -> dict:
    w = _live_window(session, window_id, "back", today)
    codes = sorted({c.strip().upper() for c in codes if c.strip()})
    if not codes:
        raise BackError("choose at least one subject")
    if len(codes) > w.max_subjects:
        raise BackError(f"at most {w.max_subjects} subjects in one registration")
    sync_backlogs(session, student)
    pending = {
        b.subject_code: b
        for b in session.scalars(
            select(BacklogSubject).where(
                BacklogSubject.student_id == student.id, BacklogSubject.status == "pending"
            )
        )
    }
    bad = [c for c in codes if c not in pending]
    if bad:
        raise BackError(f"{', '.join(bad)} is not a pending backlog of yours")
    reg = session.scalar(
        select(BackRegistration).where(
            BackRegistration.window_id == w.id, BackRegistration.student_id == student.id
        )
    )
    if reg is not None and reg.status == "confirmed":
        raise BackError("you are already registered in this window; the section can change it")
    if reg is not None and reg.charge_id:  # an unpaid earlier attempt is replaced
        old = session.get(SectionCharge, reg.charge_id)
        if old and old.status == "awaiting":
            charges.cancel(session, old)
        for it in _items(session, reg):
            session.delete(it)
        session.flush()
    if reg is None:
        reg = BackRegistration(window_id=w.id, student_id=student.id)
        session.add(reg)
        session.flush()
    fee = charges.rate(session, "back_exam", student)
    lines = [{"label": f"{c} {pending[c].subject_name}", "amount": fee} for c in codes]
    for c in codes:
        session.add(
            BackItem(
                registration_id=reg.id, subject_code=c, subject_name=pending[c].subject_name,
                semester=pending[c].semester, fee=fee, attempt=pending[c].attempts + 1,
            )
        )
    ch = charges.create(
        session, student, section="exams", kind="back_registration", return_path=RETURN_BACKS,
        description=f"Back papers: {', '.join(codes)}", lines=lines, source_type="back_registration",
        source_id=reg.id,
    )  # fmt: skip
    reg.charge_id, reg.total, reg.status = ch.id, ch.amount, "awaiting_payment"
    session.flush()
    return _reg_dict(session, reg)


def cancel_back(session: Session, student: Student, reg_id: int) -> None:
    reg = session.get(BackRegistration, reg_id)
    if reg is None or reg.student_id != student.id:
        raise BackError("no such registration")
    if reg.status != "awaiting_payment":
        raise BackError("only an unpaid registration can be cancelled here")
    if reg.charge_id:
        charges.cancel(session, session.get(SectionCharge, reg.charge_id))
    reg.status = "cancelled"


@charges.on_paid("back_registration")
def _back_paid(session: Session, c: SectionCharge) -> None:
    reg = session.get(BackRegistration, c.source_id)
    reg.status = "confirmed"
    student = session.get(Student, reg.student_id)
    for it in _items(session, reg):
        b = session.scalar(
            select(BacklogSubject).where(
                BacklogSubject.student_id == student.id, BacklogSubject.subject_code == it.subject_code
            )
        )
        if b is not None:
            b.attempts = it.attempt
    w = session.get(ExamWindow, reg.window_id)
    notify.enqueue(
        session, ("student", student.id), "exam.back_confirmed",
        {"window": w.title, "count": len(_items(session, reg))},
        channels=_channels(student), dedupe=f"back:{reg.id}:confirmed:{c.id}",
    )  # fmt: skip


@charges.on_paid("back_registration:reversed")
def _back_reversed(session: Session, c: SectionCharge) -> None:
    reg = session.get(BackRegistration, c.source_id)
    if reg is not None and reg.status == "confirmed":
        reg.status = "awaiting_payment"


def my_exam_section(session: Session, student: Student) -> dict:
    regs = session.scalars(
        select(BackRegistration).where(BackRegistration.student_id == student.id)
        .order_by(BackRegistration.id.desc())
    )  # fmt: skip
    rcs = session.scalars(
        select(RecheckRequest).where(RecheckRequest.student_id == student.id)
        .order_by(RecheckRequest.id.desc())
    )  # fmt: skip
    return {
        "backlogs": my_backlogs(session, student),
        "back_windows": windows(session, "back", only_live=True),
        "recheck_windows": windows(session, "recheck", only_live=True),
        "registrations": [_reg_dict(session, r) for r in regs],
        "rechecks": [_recheck_dict(session, r) for r in rcs],
        "rates": {
            "back_exam": charges.rate(session, "back_exam", student),
            "recheck": charges.rate(session, "recheck", student),
            "recheck_copy": charges.rate(session, "recheck_copy", student),
        },
    }


# ---------------------------------------------------------------- rechecks


def _recheck_dict(session: Session, r: RecheckRequest) -> dict:
    ch = session.get(SectionCharge, r.charge_id) if r.charge_id else None
    return {
        "id": r.id, "window_id": r.window_id, "code": r.subject_code, "name": r.subject_name,
        "semester": r.semester, "kind": r.kind, "fee": r.fee, "status": r.status,
        "charge_id": r.charge_id, "charge_status": ch.status if ch else None,
        "old_marks": r.old_marks, "new_marks": r.new_marks, "outcome": r.outcome, "note": r.note,
        "copy_ready": r.copy_ready,
    }  # fmt: skip


def result_subjects(session: Session, student: Student) -> dict[str, dict]:
    """Subjects the student has a published result in, by code, for choosing a recheck."""
    out: dict[str, dict] = {}
    for sem in exams.my_results(session, _me(student))["semesters"]:
        for sub in sem["subjects"]:
            out[sub["code"]] = {**sub, "semester": sem["semester"]}
    return out


def request_recheck(
    session: Session, student: Student, window_id: int, items: list[dict], today: date | None = None
) -> dict:
    """items: [{"code": "MA101", "copy": true}]. One charge covers the whole batch."""
    w = _live_window(session, window_id, "recheck", today)
    if not items:
        raise BackError("choose at least one subject")
    if len(items) > w.max_subjects:
        raise BackError(f"at most {w.max_subjects} subjects in one request")
    known = result_subjects(session, student)
    taken = {
        r.subject_code
        for r in session.scalars(
            select(RecheckRequest).where(
                RecheckRequest.window_id == w.id, RecheckRequest.student_id == student.id,
                RecheckRequest.status != "cancelled",
            )
        )
    }
    # an unpaid earlier batch is replaced, so the student can fix a wrong choice
    for r in session.scalars(
        select(RecheckRequest).where(
            RecheckRequest.window_id == w.id, RecheckRequest.student_id == student.id,
            RecheckRequest.status == "awaiting_payment",
        )
    ):
        r.status = "cancelled"
        taken.discard(r.subject_code)
        if r.charge_id:
            old = session.get(SectionCharge, r.charge_id)
            if old and old.status == "awaiting":
                charges.cancel(session, old)
    rows, lines, seen = [], [], set()
    for it in items:
        code = str(it.get("code", "")).strip().upper()
        copy = bool(it.get("copy"))
        if code in seen:
            continue
        seen.add(code)
        if code not in known:
            raise BackError(f"{code}: no published result for you in this subject")
        if code in taken:
            raise BackError(f"{code}: you already asked for a recheck of this subject")
        kind = "recheck_copy" if copy else "recheck"
        fee = charges.rate(session, kind, student)
        sub = known[code]
        rr = RecheckRequest(
            window_id=w.id, student_id=student.id, subject_code=code, subject_name=sub["subject"],
            semester=sub["semester"], kind=kind, fee=fee, old_marks=int(round(sub["marks"])),
        )  # fmt: skip
        session.add(rr)
        rows.append(rr)
        lines.append({"label": f"{code} {sub['subject']} ({'recheck + photocopy' if copy else 'recheck'})", "amount": fee})
    session.flush()
    ch = charges.create(
        session, student, section="exams", kind="recheck", return_path=RETURN_RECHECK,
        description=f"Recheck: {', '.join(sorted(seen))}", lines=lines,
        source_type="recheck_batch", source_id=rows[0].id,
    )  # fmt: skip
    for rr in rows:
        rr.charge_id = ch.id
    session.flush()
    return {"charge_id": ch.id, "amount": ch.amount, "items": [_recheck_dict(session, r) for r in rows]}


def cancel_recheck(session: Session, student: Student, charge_id: int) -> None:
    ch = charges.get_for_student(session, student.id, charge_id)
    if ch.kind != "recheck":
        raise BackError("not a recheck charge")
    rows = list(session.scalars(select(RecheckRequest).where(RecheckRequest.charge_id == ch.id)))
    if any(r.status != "awaiting_payment" for r in rows):
        raise BackError("only an unpaid request can be cancelled here")
    charges.cancel(session, ch)
    for r in rows:
        r.status = "cancelled"


@charges.on_paid("recheck")
def _recheck_paid(session: Session, c: SectionCharge) -> None:
    rows = list(session.scalars(select(RecheckRequest).where(RecheckRequest.charge_id == c.id)))
    for r in rows:
        if r.status == "awaiting_payment":
            r.status = "paid"
    student = session.get(Student, c.student_id)
    notify.enqueue(
        session, ("student", student.id), "exam.recheck_paid", {"count": len(rows)},
        channels=_channels(student), dedupe=f"recheck:{c.id}:paid",
    )  # fmt: skip


@charges.on_paid("recheck:reversed")
def _recheck_reversed(session: Session, c: SectionCharge) -> None:
    for r in session.scalars(select(RecheckRequest).where(RecheckRequest.charge_id == c.id)):
        if r.status == "paid":
            r.status = "awaiting_payment"


# ---------------------------------------------------------------- what the section sees


def recheck_queue(session: Session, who: Principal, status: str = "paid", window_id: int | None = None) -> list[dict]:
    _staff(who)
    stmt = select(RecheckRequest, Student).join(Student, Student.id == RecheckRequest.student_id)
    if status != "all":
        stmt = stmt.where(RecheckRequest.status == status)
    if window_id:
        stmt = stmt.where(RecheckRequest.window_id == window_id)
    rows = session.execute(stmt.order_by(RecheckRequest.subject_code, RecheckRequest.id)).all()
    return [
        {**_recheck_dict(session, r), "registration_no": s.registration_no, "student": s.full_name}
        for r, s in rows
    ]


def record_recheck(
    session: Session, who: Principal, request_id: int, new_marks: int, note: str | None = None
) -> RecheckRequest:
    _staff(who)
    r = session.get(RecheckRequest, request_id)
    if r is None:
        raise BackError("no such request")
    if r.status != "paid":
        raise BackError("only a paid request can be marked" if r.status != "done" else "already marked")
    if not isinstance(new_marks, int) or new_marks < 0:
        raise BackError("enter the marks after rechecking as a whole number")
    r.new_marks, r.note = new_marks, (note or "").strip()[:300] or None
    r.outcome = "unchanged" if new_marks == r.old_marks else "changed"
    r.status, r.decided_by_staff_id = "done", who.id
    audit.record(
        session, actor_kind=who.kind, actor_key=who.key, action="recheck.recorded",
        object_type="recheck_request", object_id=str(r.id),
        detail={"code": r.subject_code, "old": r.old_marks, "new": new_marks},
    )  # fmt: skip
    student = session.get(Student, r.student_id)
    notify.enqueue(
        session, ("student", student.id), "exam.recheck_done",
        {"code": r.subject_code, "outcome": r.outcome},
        channels=_channels(student), dedupe=f"recheck:{r.id}:done",
    )  # fmt: skip
    return r


def mark_copy_ready(session: Session, who: Principal, request_id: int) -> RecheckRequest:
    _staff(who)
    r = session.get(RecheckRequest, request_id)
    if r is None or r.kind != "recheck_copy":
        raise BackError("no such photocopy request")
    if r.status not in ("paid", "done"):
        raise BackError("the photocopy is only prepared after payment")
    r.copy_ready = True
    student = session.get(Student, r.student_id)
    notify.enqueue(
        session, ("student", student.id), "exam.copy_ready", {"code": r.subject_code},
        channels=_channels(student), dedupe=f"recheck:{r.id}:copy",
    )  # fmt: skip
    return r


def back_summary(session: Session, who: Principal, window_id: int) -> dict:
    """Per subject code: how many students registered (paid) and how many are still unpaid."""
    _staff(who)
    w = session.get(ExamWindow, window_id)
    if w is None or w.kind != "back":
        raise BackError("no such window")
    rows = session.execute(
        select(BackItem, BackRegistration, Student)
        .join(BackRegistration, BackRegistration.id == BackItem.registration_id)
        .join(Student, Student.id == BackRegistration.student_id)
        .where(BackRegistration.window_id == w.id, BackRegistration.status != "cancelled")
        .order_by(BackItem.subject_code, Student.registration_no)
    ).all()
    by: dict[str, dict] = defaultdict(lambda: {"code": "", "name": "", "confirmed": 0, "unpaid": 0, "students": []})
    for it, reg, s in rows:
        d = by[it.subject_code]
        d["code"], d["name"] = it.subject_code, it.subject_name
        d["confirmed" if reg.status == "confirmed" else "unpaid"] += 1
        d["students"].append(
            {"registration_no": s.registration_no, "name": s.full_name, "status": reg.status,
             "reg_id": reg.id, "result": it.result, "attempt": it.attempt}  # fmt: skip
        )
    return {"window": _window_dict(w), "subjects": sorted(by.values(), key=lambda d: d["code"])}


def back_csv(session: Session, who: Principal, window_id: int) -> str:
    data = back_summary(session, who, window_id)
    out = io.StringIO()
    wr = csv.writer(out)
    wr.writerow(["subject_code", "subject", "registration_no", "name", "status", "attempt"])
    for sub in data["subjects"]:
        for st in sub["students"]:
            wr.writerow([sub["code"], sub["name"], st["registration_no"], st["name"], st["status"], st["attempt"]])
    return out.getvalue()


def record_back_result(
    session: Session, who: Principal, reg_id: int, code: str, passed: bool
) -> None:
    _staff(who)
    reg = session.get(BackRegistration, reg_id)
    if reg is None or reg.status != "confirmed":
        raise BackError("only a confirmed registration can be marked")
    it = session.get(BackItem, (reg.id, code.strip().upper()))
    if it is None:
        raise BackError("that subject is not in this registration")
    it.result = "pass" if passed else "fail"
    if passed:
        b = session.scalar(
            select(BacklogSubject).where(
                BacklogSubject.student_id == reg.student_id, BacklogSubject.subject_code == it.subject_code
            )
        )
        if b is not None:
            b.status, b.cleared_on = "cleared", datetime.now(UTC).date()
        student = session.get(Student, reg.student_id)
        student.backlog_count = max(0, (student.backlog_count or 0) - 1)
    audit.record(
        session, actor_kind=who.kind, actor_key=who.key, action="back_result.recorded",
        object_type="back_registration", object_id=str(reg.id),
        detail={"code": it.subject_code, "passed": passed},
    )  # fmt: skip
