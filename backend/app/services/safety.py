"""Safety on campus: SOS, the warden's night roll call, the visitor log, and who to call."""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import (
    Bed,
    BedAllotment,
    Block,
    Hostel,
    Request,
    RollCall,
    Room,
    SosAlert,
    Staff,
    StaffRole,
    Student,
    Visitor,
)
from app.notify import service as notify
from app.security.principal import Principal

SOS_KINDS = ("medical", "safety", "harassment", "mental_health", "other")
RESPONDERS = ("warden", "guard", "admin", "super_admin", "principal")


class SafetyError(eng.EngineError):
    pass


def hostel_of(session: Session, student_id: int) -> int | None:
    return session.scalar(
        select(Block.hostel_id)
        .join(Room, Room.block_id == Block.id)
        .join(Bed, Bed.room_id == Room.id)
        .join(BedAllotment, BedAllotment.bed_id == Bed.id)
        .where(BedAllotment.student_id == student_id, BedAllotment.to_date.is_(None))
    )


# ------------------------------------------------------------ SOS


def raise_sos(
    session: Session,
    who: Principal,
    *,
    kind: str,
    note: str | None,
    place: str | None,
    lat: float | None,
    lng: float | None,
    now: datetime | None = None,
) -> SosAlert:
    if who.kind != "student":
        raise eng.NotAllowed("only students raise an SOS")
    if kind not in SOS_KINDS:
        raise SafetyError(f"kind must be one of {list(SOS_KINDS)}")
    now = now or datetime.now(UTC)
    open_one = session.scalars(
        select(SosAlert).where(SosAlert.student_id == who.id, SosAlert.status != "resolved")
    ).first()
    if open_one:
        return open_one  # pressing the button twice must not page everyone twice
    s = session.get(Student, who.id)
    hostel_id = hostel_of(session, s.id)
    a = SosAlert(
        student_id=s.id,
        kind=kind,
        note=(note or "")[:300] or None,
        place=(place or "")[:160] or None,
        latitude=lat,
        longitude=lng,
    )
    session.add(a)
    session.flush()
    ids: set[int] = set(
        session.scalars(
            select(StaffRole.staff_id).where(
                StaffRole.role.in_(("admin", "super_admin", "principal", "guard"))
            )
        )
    )
    if hostel_id:
        ids |= set(
            session.scalars(
                select(StaffRole.staff_id).where(
                    StaffRole.role == "warden", StaffRole.hostel_id == hostel_id
                )
            )
        )
    where = a.place or (f"hostel {hostel_id}" if hostel_id else "location not given")
    for sid in sorted(ids):
        notify.enqueue(
            session,
            ("staff", sid),
            "sos.alert",
            {
                "student": s.full_name,
                "kind": kind.replace("_", " "),
                "place": where,
                "note": a.note or "",
            },
            channels=("in_app", "sms"),
            dedupe=f"sos:{a.id}:{sid}",
            now=now,
        )
    audit.record(
        session,
        actor_kind="student",
        actor_key=who.key,
        action="sos.raise",
        object_type="sos_alert",
        object_id=a.id,
        detail={"kind": kind},
        at=now,
    )
    return a


def _sos_dict(session: Session, a: SosAlert, staff_view: bool) -> dict:
    out = {
        "id": a.id,
        "kind": a.kind,
        "note": a.note,
        "place": a.place,
        "status": a.status,
        "at": a.created_at.isoformat(),
        "acknowledged_at": a.acknowledged_at.isoformat() if a.acknowledged_at else None,
        "resolution_note": a.resolution_note,
    }
    if staff_view:
        s = session.get(Student, a.student_id)
        out |= {
            "student": s.full_name,
            "registration_no": s.registration_no,
            "mobile": s.mobile,
            "lat": a.latitude,
            "lng": a.longitude,
        }
        from app.models import LocalGuardian  # noqa: PLC0415

        g = session.scalar(select(LocalGuardian).where(LocalGuardian.student_id == a.student_id))
        out["local_guardian"] = None if g is None else {
            "name": g.full_name, "mobile": g.mobile, "relation": g.relation, "address": g.address,
        }  # fmt: skip
    return out


def sos_list(session: Session, who: Principal) -> list[dict]:
    if who.kind == "student":
        rows = session.scalars(
            select(SosAlert)
            .where(SosAlert.student_id == who.id)
            .order_by(SosAlert.id.desc())
            .limit(10)
        ).all()
        return [_sos_dict(session, a, False) for a in rows]
    if not who.has_role(*RESPONDERS):
        raise eng.NotAllowed("not allowed")
    stmt = select(SosAlert).order_by(SosAlert.status.desc(), SosAlert.id.desc()).limit(100)
    rows = session.scalars(stmt).all()
    if not who.has_role("admin", "super_admin", "principal", "guard"):
        mine = {s.hostel_id for s in who.scopes if s.role == "warden"}
        rows = [a for a in rows if hostel_of(session, a.student_id) in mine]
    return [_sos_dict(session, a, True) for a in rows]


def sos_act(session: Session, who: Principal, alert_id: int, action: str, note: str | None) -> dict:
    if who.kind != "staff" or not who.has_role(*RESPONDERS):
        raise eng.NotAllowed("not allowed")
    a = session.get(SosAlert, alert_id)
    if a is None:
        raise eng.NotAllowed("not found")
    now = datetime.now(UTC)
    if action == "acknowledge" and a.status == "open":
        a.status, a.acknowledged_by_staff_id, a.acknowledged_at = "acknowledged", who.id, now
        st = session.get(Staff, who.id)
        notify.enqueue(
            session,
            ("student", a.student_id),
            "sos.ack",
            {"by": st.full_name if st else "staff"},
            channels=("in_app", "sms"),
            dedupe=f"sos:{a.id}:ack",
        )
    elif action == "resolve" and a.status != "resolved":
        if not (note or "").strip():
            raise SafetyError("write what was done")
        a.status, a.resolved_by_staff_id, a.resolved_at = "resolved", who.id, now
        a.resolution_note = note.strip()[:500]
    else:
        raise SafetyError("that cannot be done now")
    audit.record(
        session,
        actor_kind="staff",
        actor_key=who.key,
        action=f"sos.{action}",
        object_type="sos_alert",
        object_id=a.id,
        at=now,
    )
    session.flush()
    return _sos_dict(session, a, True)


# ------------------------------------------------------------ roll call


def _hostels_of(who: Principal) -> set[int]:
    return {s.hostel_id for s in who.scopes if s.role == "warden" and s.hostel_id}


def _may_run(who: Principal, hostel_id: int) -> bool:
    return who.has_role("admin", "super_admin") or hostel_id in _hostels_of(who)


def rollcall_sheet(session: Session, who: Principal, hostel_id: int) -> dict:
    if who.kind != "staff" or not _may_run(who, hostel_id):
        raise eng.NotAllowed("not allowed")
    rows = session.execute(
        select(Student.id, Student.registration_no, Student.full_name, Room.number)
        .join(BedAllotment, BedAllotment.student_id == Student.id)
        .join(Bed, Bed.id == BedAllotment.bed_id)
        .join(Room, Room.id == Bed.room_id)
        .join(Block, Block.id == Room.block_id)
        .where(Block.hostel_id == hostel_id, BedAllotment.to_date.is_(None))
        .order_by(Room.number, Student.registration_no)
    ).all()
    today = session.scalar(
        select(RollCall).where(RollCall.hostel_id == hostel_id, RollCall.day == date.today())
    )
    h = session.get(Hostel, hostel_id)
    return {
        "hostel": h.name,
        "hostel_id": hostel_id,
        "day": date.today().isoformat(),
        "students": [{"registration_no": r[1], "name": r[2], "room": r[3]} for r in rows],
        "done": None
        if today is None
        else {"absent": len(today.absent), "unexplained": len(today.unexplained)},
    }


def _on_a_pass(session: Session, student_id: int, now: datetime) -> bool:
    for r in session.scalars(
        select(Request).where(
            Request.kind == "gatepass",
            Request.requester_student_id == student_id,
            Request.status.in_(("out", "approved")),
        )
    ):
        if r.status == "out":
            return True
        if (
            datetime.fromisoformat(r.payload["from_at"]) - timedelta(hours=1)
            <= now
            <= datetime.fromisoformat(r.payload["to_at"])
        ):
            return True
    return False


def take_rollcall(session: Session, who: Principal, hostel_id: int, absent: list[str]) -> dict:
    """Record who is missing; those with no pass out are "unexplained" and get raised at once."""
    sheet = rollcall_sheet(session, who, hostel_id)
    valid = {s["registration_no"] for s in sheet["students"]}
    bad = [a for a in absent if a not in valid]
    if bad:
        raise SafetyError(f"not in this hostel: {', '.join(bad[:3])}")
    now = datetime.now(UTC)
    missing = session.scalars(
        select(Student).where(Student.registration_no.in_(absent or ["-"]))
    ).all()
    unexplained = [s for s in missing if not _on_a_pass(session, s.id, now)]
    rc = session.scalar(
        select(RollCall).where(RollCall.hostel_id == hostel_id, RollCall.day == date.today())
    )
    if rc is None:
        rc = RollCall(hostel_id=hostel_id, day=date.today(), taken_by_staff_id=who.id, taken_at=now)
        session.add(rc)
    rc.taken_by_staff_id, rc.taken_at = who.id, now
    rc.absent = [s.id for s in missing]
    rc.unexplained = [s.id for s in unexplained]
    session.flush()
    alerts = set(
        session.scalars(
            select(StaffRole.staff_id).where(StaffRole.role.in_(("admin", "super_admin")))
        )
    ) | {s.id for s in [session.get(Staff, who.id)] if s}
    for s in unexplained:
        for sid in sorted(alerts):
            notify.enqueue(
                session,
                ("staff", sid),
                "rollcall.absent",
                {"student": s.full_name},
                dedupe=f"roll:{rc.day}:{s.id}:{sid}",
                now=now,
            )
    audit.record(
        session,
        actor_kind="staff",
        actor_key=who.key,
        action="rollcall.take",
        object_type="hostel",
        object_id=hostel_id,
        detail={"absent": len(missing), "unexplained": len(unexplained)},
        at=now,
    )
    return {
        "absent": len(missing),
        "unexplained": [
            {"registration_no": s.registration_no, "name": s.full_name} for s in unexplained
        ],
    }


# ------------------------------------------------------------ visitors


def _vdict(session: Session, v: Visitor) -> dict:
    host = session.get(Student, v.host_student_id)
    return {
        "id": v.id,
        "name": v.name,
        "relation": v.relation,
        "phone": v.phone,
        "purpose": v.purpose,
        "expected": v.expected,
        "host": host.full_name,
        "host_registration_no": host.registration_no,
        "in_at": v.in_at.isoformat() if v.in_at else None,
        "out_at": v.out_at.isoformat() if v.out_at else None,
        "created_at": v.created_at.isoformat(),
    }


def preregister(
    session: Session,
    who: Principal,
    *,
    name: str,
    relation: str | None,
    phone: str | None,
    purpose: str | None,
) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("only students pre-register visitors")
    name = (name or "").strip()
    if not 2 <= len(name) <= 120:
        raise SafetyError("write the visitor's name")
    v = Visitor(
        host_student_id=who.id,
        name=name,
        relation=(relation or "")[:40] or None,
        phone=(phone or "")[:15] or None,
        purpose=(purpose or "")[:120] or None,
        expected=True,
        created_at=datetime.now(UTC),
    )
    session.add(v)
    session.flush()
    return _vdict(session, v)


def visitor_gate(
    session: Session,
    who: Principal,
    *,
    visitor_id: int | None,
    action: str,
    host_registration_no: str | None = None,
    name: str | None = None,
    id_last4: str | None = None,
    relation: str | None = None,
    phone: str | None = None,
    purpose: str | None = None,
) -> dict:
    """The guard logs a visitor in or out. A walk-in has no pre-registration: the guard names the
    student, and the student is told so they can refuse."""
    if who.kind != "staff" or not who.has_role("guard", "admin", "super_admin"):
        raise eng.NotAllowed("not allowed")
    now = datetime.now(UTC)
    if action == "walkin":
        host = session.scalar(
            select(Student).where(Student.registration_no == (host_registration_no or ""))
        )
        if host is None or not (name or "").strip():
            raise SafetyError("name the visitor and the student they came to see")
        if id_last4 and (len(id_last4) != 4 or not id_last4.isalnum()):
            raise SafetyError("write only the last 4 characters of the ID")
        v = Visitor(
            host_student_id=host.id,
            name=name.strip()[:120],
            relation=(relation or "")[:40] or None,
            phone=(phone or "")[:15] or None,
            id_last4=id_last4,
            purpose=(purpose or "")[:120] or None,
            expected=False,
            in_at=now,
            logged_by_staff_id=who.id,
            created_at=now,
        )
        session.add(v)
        session.flush()
    else:
        v = session.get(Visitor, visitor_id or -1)
        if v is None:
            raise eng.NotAllowed("not found")
        if action == "in" and v.in_at is None:
            v.in_at, v.logged_by_staff_id = now, who.id
        elif action == "out" and v.in_at is not None and v.out_at is None:
            v.out_at = now
        else:
            raise SafetyError("that visitor cannot be logged that way now")
    if action in ("in", "walkin"):
        notify.enqueue(
            session,
            ("student", v.host_student_id),
            "visitor.arrived",
            {"name": v.name},
            dedupe=f"visitor:{v.id}:in",
            now=now,
        )
    session.flush()
    return _vdict(session, v)


def visitors_for(session: Session, who: Principal) -> list[dict]:
    if who.kind == "student":
        rows = session.scalars(
            select(Visitor)
            .where(Visitor.host_student_id == who.id)
            .order_by(Visitor.id.desc())
            .limit(30)
        ).all()
    elif who.has_role("guard", "admin", "super_admin"):
        since = datetime.now(UTC) - timedelta(days=1)
        rows = session.scalars(
            select(Visitor)
            .where((Visitor.out_at.is_(None)) | (Visitor.created_at >= since))
            .order_by(Visitor.id.desc())
            .limit(200)
        ).all()
    else:
        raise eng.NotAllowed("not allowed")
    return [_vdict(session, v) for v in rows]


# ------------------------------------------------------------ who to call

EMERGENCY = [
    {"name": "Emergency (all services)", "number": "112", "note": "Police, fire, ambulance"},
    {"name": "Women helpline", "number": "1091", "note": "24 hours"},
    {"name": "Ambulance", "number": "108", "note": "Free, Odisha"},
    {"name": "Child and student helpline", "number": "1098", "note": "24 hours"},
    {
        "name": "Tele-MANAS (mental health)",
        "number": "14416",
        "note": "Free, 24 hours, many languages",
    },
    {"name": "Anti-ragging helpline", "number": "1800-180-5522", "note": "National, free"},
]


def help_contacts(session: Session, who: Principal) -> dict:
    mine: list[dict] = []
    if who.kind == "student":
        s = session.get(Student, who.id)
        if s.proctor:
            mine.append(
                {"name": s.proctor.full_name, "role": "Your proctor", "number": s.proctor.mobile}
            )
        hid = hostel_of(session, s.id)
        if hid:
            for w in session.scalars(
                select(Staff)
                .join(StaffRole)
                .where(StaffRole.role == "warden", StaffRole.hostel_id == hid)
            ):
                mine.append({"name": w.full_name, "role": "Hostel warden", "number": w.mobile})
    return {"emergency": EMERGENCY, "mine": [m for m in mine if m["number"]]}
