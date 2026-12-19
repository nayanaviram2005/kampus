"""Bus routes for day scholars, delay notices to the people on a route, and moving between
day-scholar and hosteller status."""

from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import BedAllotment, BusRider, BusRoute, Student
from app.notify import service as notify
from app.notify.service import channels_for as _channels_for
from app.security.principal import Principal


class TransportError(eng.EngineError):
    pass


def _route_dict(r: BusRoute, riders: int = 0) -> dict:
    return {
        "id": r.id, "name": r.name, "stops": r.stops, "morning": r.morning_departure,
        "evening": r.evening_departure, "notes": r.notes, "riders": riders,
    }  # fmt: skip


def routes_view(session: Session, who: Principal) -> dict:
    counts = {
        rid: n
        for rid, n in session.execute(
            select(BusRider.route_id, func.count()).group_by(BusRider.route_id)
        ).all()
    }
    routes = session.scalars(select(BusRoute).order_by(BusRoute.name)).all()
    mine = None
    if who.kind == "student":
        rider = session.get(BusRider, who.id)
        mine = {"route_id": rider.route_id, "stop": rider.stop} if rider else None
    return {"routes": [_route_dict(r, counts.get(r.id, 0)) for r in routes], "mine": mine}


def ride(session: Session, who: Principal, route_id: int, stop: str | None) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("only students pick a route")
    route = session.get(BusRoute, route_id)
    if route is None:
        raise TransportError("no such route")
    stop = (stop or "").strip() or None
    if stop and stop not in route.stops:
        raise TransportError("that stop is not on this route")
    rider = session.get(BusRider, who.id)
    if rider is None:
        session.add(BusRider(student_id=who.id, route_id=route.id, stop=stop))
    else:
        rider.route_id, rider.stop = route.id, stop
    session.flush()
    return {"route_id": route.id, "stop": stop}


def leave(session: Session, who: Principal) -> None:
    rider = session.get(BusRider, who.id)
    if rider:
        session.delete(rider)
        session.flush()


def save_route(
    session: Session, who: Principal, *, route_id: int | None, name: str, stops: list[str],
    morning: str | None, evening: str | None, notes: str | None,
) -> BusRoute:  # fmt: skip
    if not who.has_role("admin", "super_admin"):
        raise eng.NotAllowed("only an administrator edits bus routes")
    name = name.strip()
    stops = [s.strip() for s in stops if s.strip()]
    if not name or len(stops) < 2:
        raise TransportError("a route needs a name and at least two stops")
    r = session.get(BusRoute, route_id) if route_id else None
    if r is None:
        r = BusRoute(name=name)
        session.add(r)
    r.name, r.stops, r.morning_departure, r.evening_departure, r.notes = (
        name, stops, morning, evening, notes,
    )  # fmt: skip
    session.flush()
    return r


def announce_delay(session: Session, who: Principal, route_id: int, minutes: int, note: str) -> int:
    """Tell everyone who rides this route. Feature-phone riders also get an SMS."""
    if not who.has_role("admin", "super_admin"):
        raise eng.NotAllowed("only an administrator announces a delay")
    route = session.get(BusRoute, route_id)
    if route is None:
        raise TransportError("no such route")
    note = note.strip()[:120] or "running late"
    sent = 0
    now = datetime.now(UTC)
    for student in session.scalars(
        select(Student)
        .join(BusRider, Student.id == BusRider.student_id)
        .where(BusRider.route_id == route.id)
    ):
        channels = _channels_for(student)
        sent += notify.enqueue(
            session, ("student", student.id), "transport.delay",
            {"route": route.name, "note": note, "minutes": minutes}, channels=channels,
            dedupe=f"bus:{route.id}:{now:%Y%m%d%H%M}:{student.id}", now=now,
        )  # fmt: skip
    audit.record(
        session, actor_kind="staff", actor_key=who.key, action="transport.delay",
        object_type="bus_route", object_id=route.id, detail={"minutes": minutes, "note": note},
    )  # fmt: skip
    return sent


def set_residence(session: Session, who: Principal, registration_no: str, residence: str) -> dict:
    """Day scholar <-> hosteller. Going to day scholar gives up the bed (history is kept); going
    to hosteller only records the status, since a bed still has to be allotted by the warden."""
    if not who.has_role("admin", "super_admin", "warden"):
        raise eng.NotAllowed("only the warden or administration change residence")
    if residence not in ("hosteller", "day_scholar"):
        raise TransportError("residence must be hosteller or day_scholar")
    s = session.scalar(select(Student).where(Student.registration_no == registration_no))
    if s is None:
        raise TransportError("no such student")
    if s.residence_type == residence:
        return {"registration_no": s.registration_no, "residence": residence, "changed": False}
    if residence == "day_scholar":
        for a in session.scalars(
            select(BedAllotment).where(
                BedAllotment.student_id == s.id, BedAllotment.to_date.is_(None)
            )
        ):
            a.to_date = date.today()
    s.residence_type = residence
    audit.record(
        session, actor_kind="staff", actor_key=who.key, action="student.residence",
        object_type="student", object_id=s.id, detail={"to": residence},
    )  # fmt: skip
    session.flush()
    return {"registration_no": s.registration_no, "residence": residence, "changed": True}
