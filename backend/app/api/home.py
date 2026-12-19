"""What the home screens need: who am I, what do I owe, how is the campus doing, plus the demo
tools (phone simulator, gateway switch, "run the worker now") that exist only in dev."""

import hmac
from collections import Counter
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_session, settled_principal
from app.config import settings
from app.engine.requests import escalate_overdue
from app.models import (
    AppFlag,
    BedAllotment,
    Notice,
    NoticeRecipient,
    Request,
    SmsMessage,
    Staff,
    Student,
    StudentDue,
)
from app.security.principal import Principal
from app.security.ratelimit import RateLimiter
from app.services import certificates, complaints, gatepass, insights, smscmd
from app.services import notices as notice_svc
from app.worker import process_due
from app.workflows import complaint as complaint_wf
from app.workflows import gatepass as gatepass_wf

router = APIRouter(prefix="/api", tags=["home"])

DONE = {"closed", "returned", "issued", "rejected", "withdrawn", "expired", "revoked"}
MANAGER_ROLES = ("warden", "admin", "super_admin", "hod", "registrar", "clerk", "accounts")


@router.get("/me/summary")
def my_summary(
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    if who.kind == "student":
        s = session.get(Student, who.id)
        return {
            "kind": "student",
            "key": who.key,
            "name": s.full_name,
            "language": s.preferred_language,
            "residence": s.residence_type,
            "branch": s.branch.name if s.branch else None,
        }
    st = session.get(Staff, who.id)
    return {
        "kind": "staff",
        "key": who.key,
        "name": st.full_name,
        "language": st.preferred_language,
        "designation": st.designation,
        "roles": sorted(who.roles),
    }


@router.get("/dues")
def my_dues(
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    if who.kind != "student":
        raise HTTPException(403, "students only")
    today = datetime.now(UTC).date()
    rows = session.scalars(
        select(StudentDue).where(StudentDue.student_id == who.id).order_by(StudentDue.due_date)
    ).all()
    items = [
        {
            "head": d.fee_head.name,
            "year": d.academic_year,
            "due": d.amount_due,
            "paid": d.amount_paid,
            "balance": max(d.amount_due - d.amount_paid, 0),
            "due_date": d.due_date.isoformat(),
            "overdue": d.amount_paid < d.amount_due and d.due_date < today,
        }
        for d in rows
    ]
    return {"items": items, "outstanding": sum(i["balance"] for i in items)}


@router.get("/dashboard")
def dashboard(
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    """Numbers for the staff overview. Each person sees only the requests their role may see,
    because the figures are computed from the same scoped lists the queues use."""
    if who.kind != "staff":
        raise HTTPException(403, "staff only")
    now = datetime.now(UTC)
    sources = {
        "complaints": complaints.list_for,
        "gate": gatepass.list_for,
        "certificates": certificates.list_for,
    }
    kinds: dict[str, dict] = {}
    all_rows: list[Request] = []
    for name, fn in sources.items():
        try:
            rows = fn(session, who, limit=5000)
        except Exception:  # a role with no view of this kind simply has nothing here
            rows = []
        open_rows = [r for r in rows if r.status not in DONE]
        kinds[name] = {
            "total": len(rows),
            "open": len(open_rows),
            "overdue": sum(1 for r in open_rows if r.sla_due_at and r.sla_due_at < now),
            "escalated": sum(1 for r in open_rows if r.escalation_level > 0),
            "by_status": dict(Counter(r.status for r in rows)),
        }
        all_rows += rows

    closed = [r for r in all_rows if r.status in DONE and r.closed_at]
    on_time = [r for r in closed if r.sla_breached_at is None]
    cmp_closed = [r for r in closed if r.kind == complaint_wf.KIND and r.status == "closed"]
    hours = [(r.closed_at - r.created_at).total_seconds() / 3600 for r in cmp_closed]

    today = now.date()
    per_day = Counter(  # always UTC days: the driver may hand timestamps back in the server zone
        d
        for d in (r.created_at.astimezone(UTC).date() for r in all_rows)
        if d >= today - timedelta(days=6)
    )
    week = [
        {
            "date": (today - timedelta(days=i)).isoformat(),
            "count": per_day.get(today - timedelta(days=i), 0),
        }
        for i in range(6, -1, -1)
    ]
    categories = Counter(
        r.payload.get("category", "other")
        for r in all_rows
        if r.kind == complaint_wf.KIND and r.status not in DONE
    )

    # How well notices reach people (the author's own, or all for an admin).
    stmt = select(func.count(), func.count(NoticeRecipient.read_at)).join(
        Notice, Notice.id == NoticeRecipient.notice_id
    )
    if not who.has_role("admin", "super_admin"):
        stmt = stmt.where(Notice.author_staff_id == who.id)
    sent, read = session.execute(stmt).one()

    is_admin = who.has_role("admin", "super_admin")
    res = insights.resolution(all_rows)
    return {
        "ageing": insights.ageing(all_rows, now),
        "resolution": res,
        "sla": insights.sla_breaches(session, all_rows, now),
        "workload": insights.workload(session, all_rows, now),
        "repeat": insights.repeat_issues(session, all_rows, now),
        "recent_notices": insights.notice_reach(session, who.id, is_admin),
        "kinds": kinds,
        "open": sum(k["open"] for k in kinds.values()),
        "overdue": sum(k["overdue"] for k in kinds.values()),
        "escalated": sum(k["escalated"] for k in kinds.values()),
        "total": len(all_rows),
        "on_time_pct": round(100 * len(on_time) / len(closed)) if closed else None,
        "avg_complaint_hours": round(sum(hours) / len(hours), 1) if hours else None,
        "week": week,
        "open_complaints_by_category": dict(categories.most_common()),
        "notices": {
            "sent": sent,
            "read": read,
            "read_pct": round(100 * read / sent) if sent else None,
        },
        "can_manage": who.has_role(*MANAGER_ROLES),
    }


# ---------- dev-only demo tools ----------


def _dev_only() -> None:
    if settings.app_env != "dev":
        raise HTTPException(404, "not found")


class Gateway(BaseModel):
    up: bool


@router.get("/dev/sms")
def sms_inbox(
    mobile: str | None = None, session: Session = Depends(get_session, scope="function")
) -> dict:
    """The phone simulator: what the (simulated) SMS gateway has "sent"."""
    _dev_only()
    stmt = select(SmsMessage).order_by(SmsMessage.id.desc()).limit(50)
    if mobile:
        stmt = stmt.where(SmsMessage.to_mobile == mobile)
    flag = session.get(AppFlag, "sms_down")
    return {
        "gateway_up": not (flag and flag.value),
        "items": [
            {"id": m.id, "to": m.to_mobile, "body": m.body, "at": m.at}
            for m in session.scalars(stmt)
        ],
    }


@router.get("/dev/students")
def sample_students(session: Session = Depends(get_session, scope="function")) -> dict:
    """A few hostel residents whose mobile number is theirs alone, for the phone simulator."""
    _dev_only()
    unique = (
        select(Student.mobile).group_by(Student.mobile).having(func.count() == 1).scalar_subquery()
    )
    rows = session.execute(
        select(Student.registration_no, Student.full_name, Student.mobile)
        .join(BedAllotment, BedAllotment.student_id == Student.id)
        .where(BedAllotment.to_date.is_(None), Student.mobile.in_(unique))
        .order_by(Student.registration_no)
        .limit(6)
    )
    return {"items": [{"registration_no": r, "name": n, "mobile": m} for r, n, m in rows]}


@router.post("/dev/sms/gateway")
def sms_gateway_switch(
    body: Gateway, session: Session = Depends(get_session, scope="function")
) -> dict:
    _dev_only()
    flag = session.get(AppFlag, "sms_down") or AppFlag(key="sms_down", value=False)
    flag.value = not body.up
    session.add(flag)
    return {"gateway_up": body.up}


@router.post("/dev/tick")
def run_worker_once(session: Session = Depends(get_session, scope="function")) -> dict:
    """Same work the background worker does, once, so a demo needs no second terminal."""
    _dev_only()
    sent = process_due(session)
    escalated = (
        escalate_overdue(session)
        + complaint_wf.auto_close_stale(session)
        + gatepass_wf.expire_unused(session)
        + notice_svc.publish_due(session)
    )
    return {**sent, "escalated": escalated}


# ---------- inbound SMS (what a feature-phone student sends) ----------

sms_limiter = RateLimiter(20)  # per sender number, per minute


class Inbound(BaseModel):
    from_mobile: str
    text: str
    message_id: str | None = None  # the provider's id; a retried webhook must not act twice


@router.post("/sms/inbound")
def sms_inbound(
    body: Inbound,
    session: Session = Depends(get_session, scope="function"),
    x_gateway_secret: str | None = Header(default=None),
) -> dict:
    """Webhook the SMS provider calls. In development anyone may call it (that is how the phone
    simulator works); anywhere else the provider's shared secret is required."""
    if settings.app_env != "dev" and not (
        settings.sms_webhook_secret
        and x_gateway_secret
        and hmac.compare_digest(x_gateway_secret, settings.sms_webhook_secret)
    ):
        raise HTTPException(404, "not found")
    mobile = "".join(ch for ch in body.from_mobile if ch.isdigit())[-10:]
    if not sms_limiter.allow(mobile or "unknown"):
        raise HTTPException(429, "too many messages, wait a minute", headers={"Retry-After": "60"})

    def work() -> dict:
        reply = smscmd.handle(session, mobile, body.text)
        smscmd.record_reply(session, mobile, reply)
        return {"reply": reply}

    if body.message_id:
        from app.engine import idempotency

        actor = Principal("system", 0, f"sms:{mobile}")
        fp = idempotency.fingerprint("sms.inbound", {"m": mobile, "t": body.text})
        try:
            out, replayed = idempotency.run_once(session, actor, f"sms:{body.message_id}", fp, work)
        except idempotency.KeyReused:
            raise HTTPException(422, "message id already used for a different message") from None
        return {**out, "replayed": replayed}
    return {**work(), "replayed": False}
