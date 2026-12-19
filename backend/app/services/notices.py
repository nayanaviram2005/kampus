"""Targeted notices: choose an audience with filters, send, then see who got it, read it, acted.

Authors can only reach people inside their own remit: a warden reaches residents of their
hostel, an HoD their department, a proctor their wards. The audience filters are intersected
with that remit by the server, so a tampered request cannot widen it.
"""

from datetime import UTC, date, datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import ColumnElement, and_, exists, false, func, or_, select, update
from sqlalchemy.orm import Session

from app.engine import requests as eng
from app.ids.errors import InvalidIdError, clean
from app.models import (
    Bed,
    BedAllotment,
    Block,
    Branch,
    Department,
    Notice,
    NoticeRecipient,
    Notification,
    Room,
    Staff,
    StaffRole,
    Student,
    StudentDue,
)  # fmt: skip
from app.notify import service as notify
from app.security.principal import Principal

MAX_ADMIN_AUDIENCE = 20_000
MAX_OTHER_AUDIENCE = 5_000
REMIND_EVERY = timedelta(hours=24)


class NoticeError(eng.EngineError):
    pass


class StudentFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    everyone: bool = False
    admission_years: list[int] = Field(default_factory=list, max_length=12)
    programmes: list[str] = Field(default_factory=list, max_length=20)  # BPUT programme codes
    branches: list[str] = Field(default_factory=list, max_length=40)
    hostel_ids: list[int] = Field(default_factory=list, max_length=20)
    residence: str | None = None  # hosteller | day_scholar
    genders: list[str] = Field(default_factory=list, max_length=3)
    has_overdue_dues: bool = False
    registration_nos: list[str] = Field(default_factory=list, max_length=500)


class StaffFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    everyone: bool = False
    roles: list[str] = Field(default_factory=list, max_length=12)
    departments: list[str] = Field(default_factory=list, max_length=20)


class Audience(BaseModel):
    model_config = ConfigDict(extra="forbid")
    students: StudentFilter | None = None
    staff: StaffFilter | None = None


# ---------- who may reach whom ----------


def _living_in(hostel_ids: list[int]):
    return (
        select(BedAllotment.student_id)
        .join(Bed, Bed.id == BedAllotment.bed_id)
        .join(Room, Room.id == Bed.room_id)
        .join(Block, Block.id == Room.block_id)
        .where(BedAllotment.to_date.is_(None), Block.hostel_id.in_(hostel_ids))
    )


def author_scope(who: Principal) -> tuple[ColumnElement | None, ColumnElement | None]:
    """(students clause, staff clause). None means unrestricted, false() means nobody."""
    if who.kind != "staff":
        raise eng.NotAllowed("only staff send notices")
    if who.has_role("admin", "super_admin"):
        return None, None
    students: list[ColumnElement] = []
    staff: list[ColumnElement] = []
    if who.has_role("clerk", "accounts"):
        return None, false()
    depts = [s.department_id for s in who.scopes if s.role == "hod" and s.department_id]
    if depts:
        students.append(
            Student.branch_id.in_(select(Branch.id).where(Branch.department_id.in_(depts)))
        )
        staff.append(Staff.department_id.in_(depts))
    hostels = [s.hostel_id for s in who.scopes if s.role == "warden" and s.hostel_id]
    if hostels:
        students.append(Student.id.in_(_living_in(hostels)))
    if who.has_role("proctor", "faculty"):
        students.append(Student.proctor_id == who.id)
    messes = [s.mess_id for s in who.scopes if s.role == "mess_manager" and s.mess_id]
    if messes:
        students.append(Student.mess_id.in_(messes))
    if not students and not staff:
        raise eng.NotAllowed("your role cannot send notices")
    return (or_(*students) if students else false()), (or_(*staff) if staff else false())


# ---------- turning filters into people ----------


def _student_where(f: StudentFilter, today: date) -> list[ColumnElement]:
    conds: list[ColumnElement] = [Student.academic_status.in_(("active", "detained", "suspended"))]
    if f.admission_years:
        conds.append(
            func.substr(Student.registration_no, 1, 2).in_(
                [f"{y % 100:02d}" for y in f.admission_years]
            )
        )
    if f.programmes:
        conds.append(func.substr(Student.registration_no, 3, 2).in_(f.programmes))
    if f.branches:
        conds.append(Student.branch_id.in_(select(Branch.id).where(Branch.code.in_(f.branches))))
    if f.hostel_ids:
        conds.append(Student.id.in_(_living_in(f.hostel_ids)))
    if f.residence:
        conds.append(Student.residence_type == f.residence)
    if f.genders:
        conds.append(Student.gender.in_(f.genders))
    if f.has_overdue_dues:
        conds.append(
            exists().where(
                StudentDue.student_id == Student.id,
                StudentDue.amount_paid < StudentDue.amount_due,
                StudentDue.due_date < today,
            )
        )
    if f.registration_nos:
        cleaned = []
        for raw in f.registration_nos:
            try:
                number = clean(raw)
            except InvalidIdError:
                number = ""
            if not (len(number) == 10 and number.isascii() and number.isdigit()):
                raise NoticeError(f"'{raw}' is not a registration number")
            cleaned.append(number)
        conds.append(Student.registration_no.in_(cleaned))
    return conds


def resolve(
    session: Session, who: Principal, audience: Audience, *, today: date | None = None
) -> tuple[list, list]:
    """Returns (student rows, staff rows). Refuses filters that would reach everyone by accident."""
    today = today or datetime.now(UTC).date()
    s_scope, t_scope = author_scope(who)
    students, staff = [], []

    sf = audience.students
    if sf is not None:
        specific = any(
            (sf.admission_years, sf.programmes, sf.branches, sf.hostel_ids, sf.residence,
             sf.genders, sf.has_overdue_dues, sf.registration_nos)
        )  # fmt: skip
        if not (sf.everyone or specific):
            raise NoticeError("choose who the students are, or pick everyone explicitly")
        conds = _student_where(sf, today)
        if s_scope is not None:
            conds.append(s_scope)
        students = session.execute(
            select(Student.id, Student.preferred_language, Student.device_type)
            .where(and_(*conds)).order_by(Student.id)
        ).all()  # fmt: skip

    tf = audience.staff
    if tf is not None:
        if not (tf.everyone or tf.roles or tf.departments):
            raise NoticeError("choose who the staff are, or pick everyone explicitly")
        conds = [Staff.status != "resigned"]
        if tf.roles:
            conds.append(
                exists().where(StaffRole.staff_id == Staff.id, StaffRole.role.in_(tf.roles))
            )
        if tf.departments:
            conds.append(
                Staff.department_id.in_(
                    select(Department.id).where(Department.code.in_(tf.departments))
                )
            )
        if t_scope is not None:
            conds.append(t_scope)
        staff = session.execute(
            select(Staff.id, Staff.preferred_language).where(and_(*conds)).order_by(Staff.id)
        ).all()
    return list(students), list(staff)


def preview(session: Session, who: Principal, audience: Audience) -> dict:
    students, staff = resolve(session, who, audience)
    names: list[str] = []
    if students:
        names += list(session.scalars(
            select(Student.full_name).where(Student.id.in_([s[0] for s in students[:5]]))
        ))  # fmt: skip
    return {"students": len(students), "staff": len(staff), "sample": names}


# ---------- lifecycle ----------


def create(
    session: Session, who: Principal, *, title: str, body: str, audience: Audience,
    priority: str = "normal", requires_ack: bool = False, title_or: str | None = None,
    body_or: str | None = None, publish_at: datetime | None = None,
    expires_at: datetime | None = None, now: datetime | None = None,
) -> Notice:  # fmt: skip
    now = now or datetime.now(UTC)
    author_scope(who)  # raises NotAllowed if this role cannot send notices
    title, body = (title or "").strip(), (body or "").strip()
    if not 3 <= len(title) <= 160 or not 3 <= len(body) <= 5000:
        raise NoticeError("a notice needs a title (3-160 characters) and a message")
    if priority not in ("normal", "important", "urgent"):
        raise NoticeError("priority must be normal, important or urgent")
    if expires_at and expires_at <= (publish_at or now):
        raise NoticeError("the notice must expire after it is published")
    if priority == "urgent" and not who.has_role("admin", "super_admin", "warden", "hod"):
        raise NoticeError("only admins, wardens and heads of department send urgent notices")
    n = Notice(
        author_staff_id=who.id, title=title, body=body, title_or=(title_or or "").strip() or None,
        body_or=(body_or or "").strip() or None, priority=priority, requires_ack=requires_ack,
        audience=audience.model_dump(mode="json", exclude_none=True),
        status="scheduled" if publish_at and publish_at > now else "draft",
        publish_at=publish_at, expires_at=expires_at,
    )  # fmt: skip
    resolve(session, who, audience)  # reject an audience that is malformed or outside the remit now
    session.add(n)
    session.flush()
    return n


def _owned(session: Session, who: Principal, notice_id: int) -> Notice:
    n = session.scalar(select(Notice).where(Notice.id == notice_id).with_for_update())
    if n is None or not (n.author_staff_id == who.id or who.has_role("admin", "super_admin")):
        raise eng.NotAllowed("not found")
    return n


def publish(
    session: Session, who: Principal, notice_id: int, *, now: datetime | None = None
) -> Notice:
    now = now or datetime.now(UTC)
    n = _owned(session, who, notice_id)
    if n.status == "published":
        return n  # publishing twice does nothing
    if n.status == "withdrawn":
        raise NoticeError("this notice was withdrawn")
    audience = Audience.model_validate(n.audience)
    # Rights are checked against the author as they are now, even for scheduled notices.
    author = who if n.author_staff_id == who.id else _principal_of(session, n.author_staff_id)
    students, staff = resolve(session, author, audience, today=now.date())
    total = len(students) + len(staff)
    if total == 0:
        raise NoticeError("this audience has nobody in it")
    cap = MAX_ADMIN_AUDIENCE if who.has_role("admin", "super_admin") else MAX_OTHER_AUDIENCE
    if total > cap:
        raise NoticeError(f"this would reach {total} people; the limit for your role is {cap}")

    people = [("student", s[0], s[1], s[2]) for s in students] + [
        ("staff", t[0], t[1], "smartphone") for t in staff
    ]
    session.add_all(
        NoticeRecipient(notice_id=n.id, recipient_kind=k, recipient_id=i) for k, i, _, _ in people
    )
    rows = []
    for kind, rid, lang, device in people:
        title = n.title_or if lang == "or" and n.title_or else n.title
        sms = n.priority == "urgent" or device != "smartphone"
        rows.append({
            "kind": kind, "id": rid, "language": lang,
            "params": {"notice_id": n.id, "title": title},
            "channels": ("in_app", "sms") if sms else ("in_app",),
        })  # fmt: skip
    notify.enqueue_bulk(session, rows, "notice.new", dedupe_prefix=f"notice{n.id}", now=now)
    n.status, n.published_at, n.audience_size = "published", now, total
    session.flush()
    return n


def _principal_of(session: Session, staff_id: int) -> Principal:
    from app.services.auth import _principal_for_staff

    return _principal_for_staff(session, staff_id)


def withdraw(session: Session, who: Principal, notice_id: int) -> Notice:
    n = _owned(session, who, notice_id)
    n.status = "withdrawn"  # recipients stop seeing it; the record of who got it stays
    return n


def publish_due(session: Session, *, now: datetime | None = None) -> int:
    """Worker job: send scheduled notices whose time has come."""
    now = now or datetime.now(UTC)
    due = session.scalars(
        select(Notice)
        .where(Notice.status == "scheduled", Notice.publish_at <= now)
        .with_for_update(skip_locked=True)
    ).all()
    sent = 0
    for n in due:
        author = _principal_of(session, n.author_staff_id)
        try:
            with session.begin_nested():
                publish(session, author, n.id, now=now)
            sent += 1
        except eng.EngineError:
            n.status = "draft"  # the author lost the right, or nobody is left: needs a human
    return sent


# ---------- the recipient's side ----------


def _visible(now: datetime):
    return and_(
        Notice.status == "published", or_(Notice.expires_at.is_(None), Notice.expires_at > now)
    )


def my_notices(
    session: Session, who: Principal, *, unread_only: bool = False, limit: int = 50,
    now: datetime | None = None,
) -> list[dict]:  # fmt: skip
    now = now or datetime.now(UTC)
    stmt = (
        select(Notice, NoticeRecipient)
        .join(NoticeRecipient, NoticeRecipient.notice_id == Notice.id)
        .where(
            NoticeRecipient.recipient_kind == who.kind,
            NoticeRecipient.recipient_id == who.id,
            _visible(now),
        )
        .order_by(Notice.published_at.desc(), Notice.id.desc())
        .limit(limit)
    )
    if unread_only:
        stmt = stmt.where(NoticeRecipient.read_at.is_(None))
    lang = notify.language_of(session, who.kind, who.id)
    return [_view(n, r, lang, full=False) for n, r in session.execute(stmt)]


def _view(n: Notice, r: NoticeRecipient, lang: str, *, full: bool) -> dict:
    use_or = lang == "or" and n.title_or
    out = {
        "id": n.id,
        "title": n.title_or if use_or else n.title,
        "priority": n.priority,
        "published_at": n.published_at,
        "requires_ack": n.requires_ack,
        "read": r.read_at is not None,
        "acknowledged": r.acted_at is not None,
    }
    if full:
        out["body"] = n.body_or if lang == "or" and n.body_or else n.body
    return out


def _recipient(session: Session, who: Principal, notice_id: int, now: datetime):
    return session.execute(
        select(Notice, NoticeRecipient)
        .join(NoticeRecipient, NoticeRecipient.notice_id == Notice.id)
        .where(
            Notice.id == notice_id,
            NoticeRecipient.recipient_kind == who.kind,
            NoticeRecipient.recipient_id == who.id,
            _visible(now),
        )
    ).first()


def _touch_notifications(session: Session, who: Principal, notice_id: int, now: datetime) -> None:
    session.execute(
        update(Notification)
        .where(
            Notification.recipient_kind == who.kind,
            Notification.recipient_id == who.id,
            Notification.template.in_(("notice.new", "notice.reminder")),
            Notification.params["notice_id"].astext == str(notice_id),
            Notification.read_at.is_(None),
        )
        .values(delivered_at=func.coalesce(Notification.delivered_at, now), read_at=now)
    )


def open_notice(session: Session, who: Principal, notice_id: int, *, now: datetime | None = None):
    """Reading a notice is what marks it read (and delivered). None if it is not theirs."""
    now = now or datetime.now(UTC)
    row = _recipient(session, who, notice_id, now)
    if row is None:
        return None
    n, r = row
    r.read_at = r.read_at or now
    _touch_notifications(session, who, notice_id, now)
    return _view(n, r, notify.language_of(session, who.kind, who.id), full=True)


def acknowledge(session: Session, who: Principal, notice_id: int, *, now: datetime | None = None):
    now = now or datetime.now(UTC)
    row = _recipient(session, who, notice_id, now)
    if row is None:
        return None
    n, r = row
    if not n.requires_ack:
        raise NoticeError("this notice does not ask for a response")
    r.read_at = r.read_at or now
    r.acted_at = r.acted_at or now
    _touch_notifications(session, who, notice_id, now)
    return _view(n, r, notify.language_of(session, who.kind, who.id), full=True)


# ---------- the author's side ----------


def my_sent(session: Session, who: Principal, *, limit: int = 50) -> list[Notice]:
    stmt = select(Notice).order_by(Notice.created_at.desc(), Notice.id.desc()).limit(limit)
    if not who.has_role("admin", "super_admin"):
        stmt = stmt.where(Notice.author_staff_id == who.id)
    return list(session.scalars(stmt))


def stats(session: Session, who: Principal, notice_id: int) -> dict:
    n = _owned(session, who, notice_id)
    delivered = exists().where(
        Notification.recipient_kind == NoticeRecipient.recipient_kind,
        Notification.recipient_id == NoticeRecipient.recipient_id,
        Notification.template.in_(("notice.new", "notice.reminder")),
        Notification.params["notice_id"].astext == str(n.id),
        Notification.delivered_at.is_not(None),
    )
    total, read, acted, got = session.execute(
        select(
            func.count(),
            func.count(NoticeRecipient.read_at),
            func.count(NoticeRecipient.acted_at),
            func.count().filter(or_(NoticeRecipient.read_at.is_not(None), delivered)),
        ).where(NoticeRecipient.notice_id == n.id)
    ).one()
    out = {
        "id": n.id, "title": n.title, "status": n.status, "sent": total, "delivered": got,
        "read": read, "unread": total - read, "requires_ack": n.requires_ack,
    }  # fmt: skip
    if n.requires_ack:
        out |= {"acknowledged": acted, "awaiting_ack": total - acted}
    return out


def not_yet_read(
    session: Session, who: Principal, notice_id: int, *, limit: int = 200
) -> list[dict]:
    n = _owned(session, who, notice_id)
    rows = session.execute(
        select(Student.registration_no, Student.full_name)
        .join(NoticeRecipient, and_(
            NoticeRecipient.recipient_kind == "student",
            NoticeRecipient.recipient_id == Student.id))
        .where(NoticeRecipient.notice_id == n.id, NoticeRecipient.read_at.is_(None))
        .order_by(Student.registration_no).limit(limit)
    )  # fmt: skip
    return [{"registration_no": r, "name": nm} for r, nm in rows]


def remind(session: Session, who: Principal, notice_id: int, *, now: datetime | None = None) -> int:
    """Nudge only people who have not read it, at most once per 24 hours each."""
    now = now or datetime.now(UTC)
    n = _owned(session, who, notice_id)
    if n.status != "published":
        raise NoticeError("only a published notice can be reminded")
    todo = session.execute(
        select(NoticeRecipient, Student.preferred_language, Student.device_type)
        .join(Student, and_(
            NoticeRecipient.recipient_kind == "student",
            NoticeRecipient.recipient_id == Student.id))
        .where(
            NoticeRecipient.notice_id == n.id, NoticeRecipient.read_at.is_(None),
            or_(NoticeRecipient.last_reminded_at.is_(None),
                NoticeRecipient.last_reminded_at <= now - REMIND_EVERY),
        )
    ).all()  # fmt: skip
    rows = []
    for r, lang, device in todo:
        r.last_reminded_at = now
        title = n.title_or if lang == "or" and n.title_or else n.title
        rows.append({
            "kind": "student", "id": r.recipient_id, "language": lang,
            "params": {"notice_id": n.id, "title": title},
            "channels": ("in_app", "sms") if device != "smartphone" else ("in_app",),
        })  # fmt: skip
    notify.enqueue_bulk(
        session, rows, "notice.reminder", dedupe_prefix=f"notice{n.id}:r{now:%Y%m%d%H}", now=now
    )
    return len(rows)
