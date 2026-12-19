# ruff: noqa: E501
"""Placement drives with rounds: the student sees where they stand, staff record who cleared."""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Opportunity, OpportunityApplication, PlacementRound, RoundResult, Student
from app.notify import service as notify
from app.security.principal import Principal
from app.services.placement import PlacementError, _own


def add_round(session: Session, who: Principal, opp_id: int, name: str, day: date | None, venue: str | None) -> dict:
    o = _own(session, who, opp_id)
    name = (name or "").strip()
    if not name:
        raise PlacementError("name the round, e.g. Aptitude test")
    pos = (session.scalar(select(func.max(PlacementRound.position)).where(PlacementRound.opportunity_id == o.id)) or 0) + 1
    r = PlacementRound(opportunity_id=o.id, position=pos, name=name[:60], day=day, venue=(venue or None))
    session.add(r)
    session.flush()
    return {"id": r.id, "position": pos, "name": r.name}


def mark(session: Session, who: Principal, opp_id: int, round_id: int, cleared: list[str], eliminated: list[str]) -> dict:
    """Record outcomes for one round. Eliminated students are rejected; clearing the last round selects."""
    o = _own(session, who, opp_id)
    r = session.get(PlacementRound, round_id)
    if r is None or r.opportunity_id != o.id:
        raise PlacementError("no such round")
    if set(cleared) & set(eliminated):
        raise PlacementError("a student cannot be both cleared and eliminated")
    last = r.position == session.scalar(select(func.max(PlacementRound.position)).where(PlacementRound.opportunity_id == o.id))
    if r.position > 1:
        prev = session.scalar(select(PlacementRound.id).where(PlacementRound.opportunity_id == o.id, PlacementRound.position == r.position - 1))
    else:
        prev = None
    done = 0
    for regs, outcome in ((cleared, "cleared"), (eliminated, "eliminated")):
        for reg in regs:
            s = session.scalar(select(Student).where(Student.registration_no == reg.strip()))
            a = session.get(OpportunityApplication, (o.id, s.id)) if s else None
            if a is None or a.status in ("withdrawn", "rejected"):
                raise PlacementError(f"{reg}: no live application")
            if prev:
                before = session.get(RoundResult, (prev, s.id))
                if before is None or before.outcome != "cleared":
                    raise PlacementError(f"{reg}: has not cleared the previous round")
            res = session.get(RoundResult, (r.id, s.id))
            if res is None:
                session.add(RoundResult(round_id=r.id, student_id=s.id, outcome=outcome))
            else:
                res.outcome = outcome
            a.status = "rejected" if outcome == "eliminated" else ("selected" if last else "shortlisted")
            word = {"rejected": "not taken forward", "selected": "selected", "shortlisted": f"through {r.name}"}[a.status]
            notify.enqueue(session, ("student", s.id), "placement.decision", {"company": o.company[:60], "result": word}, dedupe=f"round:{r.id}:{s.id}:{outcome}")
            done += 1
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="placement.round", object_type="placement_round", object_id=str(r.id), detail={"n": done})
    return {"recorded": done}


def rounds(session: Session, who: Principal, opp_id: int) -> list[dict]:
    """The rounds of a drive; a student also sees their own result for each."""
    o = session.get(Opportunity, opp_id)
    if o is None:
        raise PlacementError("not found")
    out = []
    for r in session.scalars(select(PlacementRound).where(PlacementRound.opportunity_id == o.id).order_by(PlacementRound.position)):
        d = {"id": r.id, "position": r.position, "name": r.name, "day": r.day.isoformat() if r.day else None, "venue": r.venue}
        if who.kind == "student":
            res = session.get(RoundResult, (r.id, who.id))
            d["mine"] = res.outcome if res else None
        elif who.kind == "staff":
            d["cleared"] = session.scalar(select(func.count()).select_from(RoundResult).where(RoundResult.round_id == r.id, RoundResult.outcome == "cleared"))
            d["eliminated"] = session.scalar(select(func.count()).select_from(RoundResult).where(RoundResult.round_id == r.id, RoundResult.outcome == "eliminated"))
        out.append(d)
    if who.kind == "student" and not session.get(OpportunityApplication, (o.id, who.id)):
        raise eng.NotAllowed("not found")
    return out
