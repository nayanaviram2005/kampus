"""Operational numbers for the staff dashboard, computed from the requests a person may see."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Block, Hostel, Request, Room, Staff

DONE = {"closed", "returned", "issued", "rejected", "withdrawn", "expired", "revoked"}
BUCKETS = (("under_1d", 1), ("1_3d", 3), ("3_7d", 7), ("over_7d", None))
REPEAT_WINDOW = timedelta(days=90)


def _bucket(age_days: float) -> str:
    for name, limit in BUCKETS:
        if limit is None or age_days < limit:
            return name
    return BUCKETS[-1][0]


def ageing(rows: list[Request], now: datetime) -> dict[str, int]:
    """How long the open requests have been waiting."""
    out = dict.fromkeys((b[0] for b in BUCKETS), 0)
    for r in rows:
        if r.status not in DONE:
            out[_bucket((now - r.created_at).total_seconds() / 86400)] += 1
    return out


def resolution(rows: list[Request]) -> dict:
    """Average and median hours from filing to closing, for complaints that were fixed."""
    hours = [
        (r.closed_at - r.created_at).total_seconds() / 3600
        for r in rows
        if r.kind == "complaint" and r.status == "closed" and r.closed_at
    ]
    if not hours:
        return {"avg_hours": None, "median_hours": None, "count": 0}
    return {
        "avg_hours": round(sum(hours) / len(hours), 1),
        "median_hours": round(median(hours), 1),
        "count": len(hours),
    }


def sla_breaches(session: Session, rows: list[Request], now: datetime, limit: int = 10) -> dict:
    """Open requests past their deadline, worst first, and how many closed ones missed theirs."""
    late = [r for r in rows if r.status not in DONE and r.sla_due_at and r.sla_due_at < now]
    late.sort(key=lambda r: r.sla_due_at)
    names = {
        sid: name
        for sid, name in session.execute(
            select(Staff.id, Staff.full_name).where(
                Staff.id.in_({r.assignee_staff_id for r in late[:limit] if r.assignee_staff_id})
            )
        )
    }
    return {
        "open_overdue": len(late),
        "closed_late": sum(1 for r in rows if r.status in DONE and r.sla_breached_at),
        "worst": [
            {
                "reference": r.reference,
                "kind": r.kind,
                "status": r.status,
                "hours_over": round((now - r.sla_due_at).total_seconds() / 3600, 1),
                "level": r.escalation_level,
                "assignee": names.get(r.assignee_staff_id),
            }
            for r in late[:limit]
        ],
    }


def workload(session: Session, rows: list[Request], now: datetime) -> list[dict]:
    """Open items per assigned staff member."""
    per: dict[int, dict] = defaultdict(lambda: {"open": 0, "overdue": 0})
    for r in rows:
        if r.status in DONE or not r.assignee_staff_id:
            continue
        per[r.assignee_staff_id]["open"] += 1
        if r.sla_due_at and r.sla_due_at < now:
            per[r.assignee_staff_id]["overdue"] += 1
    if not per:
        return []
    staff = session.execute(
        select(Staff.id, Staff.full_name, Staff.workload_cap).where(Staff.id.in_(per))
    )
    out = [{"name": name, "cap": cap, **per[sid]} for sid, name, cap in staff]
    return sorted(out, key=lambda x: (-x["open"], x["name"]))[:12]


def repeat_issues(session: Session, rows: list[Request], now: datetime) -> dict:
    """Complaints by hostel block and category over the last 90 days, plus the rooms that keep
    having the same fault, which usually means the first repair did not hold."""
    recent = [
        r
        for r in rows
        if r.kind == "complaint"
        and r.created_at >= now - REPEAT_WINDOW
        and r.payload.get("room_id")
    ]
    if not recent:
        return {"categories": [], "blocks": [], "rooms": []}
    room_ids = {r.payload["room_id"] for r in recent}
    where = {
        rid: (hostel, block, number)
        for rid, hostel, block, number in session.execute(
            select(Room.id, Block.hostel_id, Block.name, Room.number)
            .join(Block, Block.id == Room.block_id)
            .where(Room.id.in_(room_ids))
        )
    }
    hostel_names = {i: n for i, n in session.execute(select(Hostel.id, Hostel.name))}
    grid: dict[str, Counter] = defaultdict(Counter)
    by_room: Counter = Counter()
    for r in recent:
        hostel_id, block, number = where.get(r.payload["room_id"], (None, "?", "?"))
        label = f"{hostel_names.get(hostel_id, '?')} · {block}"
        cat = r.payload.get("category", "other")
        grid[label][cat] += 1
        by_room[(label, number, cat)] += 1
    cats = sorted({c for g in grid.values() for c in g})
    blocks = [
        {
            "label": label,
            "counts": [grid[label].get(c, 0) for c in cats],
            "total": sum(grid[label].values()),
        }
        for label in sorted(grid, key=lambda k: -sum(grid[k].values()))
    ][:12]
    rooms = [
        {"block": label, "room": number, "category": cat, "times": n}
        for (label, number, cat), n in by_room.most_common()
        if n >= 2
    ][:8]
    return {"categories": cats, "blocks": blocks, "rooms": rooms}


def notice_reach(session: Session, who_id: int, is_admin: bool, limit: int = 5) -> list[dict]:
    """Read rate of the latest notices."""
    from sqlalchemy import func

    from app.models import Notice, NoticeRecipient

    stmt = (
        select(
            Notice.id,
            Notice.title,
            func.count(NoticeRecipient.recipient_id),
            func.count(NoticeRecipient.read_at),
        )
        .join(NoticeRecipient, NoticeRecipient.notice_id == Notice.id)
        .group_by(Notice.id)
        .order_by(Notice.id.desc())
        .limit(limit)
    )
    if not is_admin:
        stmt = stmt.where(Notice.author_staff_id == who_id)
    return [
        {"id": i, "title": t, "sent": s, "read": r, "read_pct": round(100 * r / s) if s else 0}
        for i, t, s, r in session.execute(stmt)
    ]
