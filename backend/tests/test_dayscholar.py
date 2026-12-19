"""Day scholars: campus passes decided by proctor/HoD, bus routes with delay notices,
campus complaints, and changing residence."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.models import BedAllotment, Student
from tests import test_fees as tf
from tests.test_fees import sign_in

campus = tf.campus


def window(hours=2, start_in=1):
    a = datetime.now(UTC) + timedelta(hours=start_in)
    return a.isoformat(), (a + timedelta(hours=hours)).isoformat()


def test_day_scholar_early_leave_is_decided_by_their_proctor_not_a_warden(campus):
    db, acc, c = campus
    ds = sign_in(c, acc["student (day scholar)"])
    a, b = window()
    body = {"type": "early_leave", "from_at": a, "to_at": b, "destination": "home",
            "reason": "fever, going home"}  # fmt: skip
    r = c.post("/api/gatepasses", json=body, headers=ds)
    assert r.status_code == 201, r.text
    ref = r.json()["reference"]
    assert r.json()["status"] == "awaiting_warden"

    # a hosteller cannot use the campus pass
    hs = sign_in(c, acc["student (hosteller)"])
    assert c.post("/api/gatepasses", json=body, headers=hs).status_code == 422

    # the hostel warden cannot decide it
    wd = sign_in(c, acc["warden"])
    assert c.post(
        f"/api/gatepasses/{ref}/actions", json={"action": "approve"}, headers=wd
    ).status_code in (403, 404)

    me = db.scalar(select(Student).where(Student.registration_no == acc["student (day scholar)"]))
    assert me.proctor is not None  # the proctor is who decides; the demo uses admin as stand-in
    admin = sign_in(c, acc["admin"])
    ok = c.post(f"/api/gatepasses/{ref}/actions", json={"action": "approve"}, headers=admin)
    assert ok.status_code == 200 and ok.json()["status"] == "approved"


def test_bus_route_ride_and_delay_notice_reaches_only_riders(campus):
    db, acc, c = campus
    ds = sign_in(c, acc["student (day scholar)"])
    hs = sign_in(c, acc["student (hosteller)"])
    routes = c.get("/api/transport", headers=ds).json()["routes"]
    assert len(routes) >= 2
    r0 = routes[0]
    assert (
        c.post(
            "/api/transport/ride", json={"route_id": r0["id"], "stop": "nowhere"}, headers=ds
        ).status_code
        == 422
    )
    assert (
        c.post(
            "/api/transport/ride", json={"route_id": r0["id"], "stop": r0["stops"][0]}, headers=ds
        ).status_code
        == 200
    )
    assert c.get("/api/transport", headers=ds).json()["mine"]["route_id"] == r0["id"]

    assert (
        c.post(
            f"/api/transport/routes/{r0['id']}/delay",
            json={"minutes": 20, "note": "breakdown"},
            headers=ds,
        ).status_code
        == 403
    )
    admin = sign_in(c, acc["admin"])
    told = c.post(
        f"/api/transport/routes/{r0['id']}/delay",
        json={"minutes": 20, "note": "breakdown"},
        headers=admin,
    )
    assert told.status_code == 200 and told.json()["told"] >= 1
    n = c.get("/api/notifications", headers=ds).json()
    assert any("breakdown" in str(x) for x in (n.get("items") or n))
    n2 = c.get("/api/notifications", headers=hs).json()
    assert not any("breakdown" in str(x) for x in (n2.get("items") or n2))


def test_transport_complaint_from_a_day_scholar_goes_to_admin(campus):
    db, acc, c = campus
    ds = sign_in(c, acc["student (day scholar)"])
    r = c.post(
        "/api/complaints",
        json={
            "category": "transport",
            "description": "bus 2 never came",
            "location": "Cuttack bus stop",
        },
        headers=ds,
    )
    assert r.status_code == 201, r.text
    ref = r.json()["reference"]
    admin = sign_in(c, acc["admin"])
    assert c.get(f"/api/complaints/{ref}", headers=admin).status_code == 200


def test_admin_moves_a_hosteller_to_day_scholar_and_the_bed_is_freed(campus):
    db, acc, c = campus
    admin = sign_in(c, acc["admin"])
    reg = acc["student (hosteller)"]
    r = c.post(f"/api/students/{reg}/residence", json={"residence": "day_scholar"}, headers=admin)
    assert r.status_code == 200 and r.json()["changed"]
    me = db.scalar(select(Student).where(Student.registration_no == reg))
    open_bed = db.scalar(
        select(BedAllotment).where(BedAllotment.student_id == me.id, BedAllotment.to_date.is_(None))
    )
    assert open_bed is None and me.residence_type == "day_scholar"
    stu = sign_in(c, reg)
    assert (
        c.post(
            "/api/students/" + reg + "/residence", json={"residence": "hosteller"}, headers=stu
        ).status_code
        == 403
    )
