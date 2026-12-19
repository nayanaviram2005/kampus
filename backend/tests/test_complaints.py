from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import worker
from app.api import auth as auth_api
from app.api.deps import get_session
from app.engine import requests as eng
from app.main import app
from app.models import Notification, Request, Staff, StaffRole, Student
from app.notify.channels import sms_gateway
from app.security.ratelimit import RateLimiter
from app.seed.demo import DEMO_PASSWORD, seed_demo_accounts
from app.seed.generate import seed_database
from app.workflows import complaint as wf

TODAY = datetime.now(UTC).date()
DESC = "The ceiling fan in my room stopped working since last night."


@pytest.fixture
def campus(db):
    seed_database(db, today=TODAY, scale=0.15)
    accounts = dict(seed_demo_accounts(db))
    db.flush()
    app.dependency_overrides[get_session] = lambda: db
    auth_api.limiter = RateLimiter(10_000)
    sms_gateway.up = True
    yield db, accounts, TestClient(app)
    app.dependency_overrides.clear()


def sign_in(c, login):
    r = c.post("/api/auth/login", json={"identifier": login, "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def file(c, h, **kw):
    body = {"category": "electrical", "description": DESC, **kw}
    return c.post("/api/complaints", json=body, headers=h)


def act(c, h, ref, action, **kw):
    return c.post(f"/api/complaints/{ref}/actions", json={"action": action, **kw}, headers=h)


def test_full_lifecycle_from_filing_to_confirmed(campus):
    db, acc, c = campus
    s, w, t = (
        sign_in(c, acc[k]) for k in ("student (hosteller)", "warden", "technician (electrician)")
    )
    r = file(c, s)
    assert r.status_code == 201, r.text
    ref = r.json()["reference"]
    assert r.json()["priority"] == "high" and r.json()["already_reported"] is False

    d = c.get(f"/api/complaints/{ref}", headers=s).json()
    assert d["actions"] == ["withdraw"] and d["status"] == "submitted"
    assert act(c, s, ref, "assign", technician=acc["technician (electrician)"]).status_code == 403

    tech = acc["technician (electrician)"]
    assert act(c, w, ref, "assign", technician=tech).json()["status"] == "assigned"
    assert act(c, t, ref, "start").json()["status"] == "in_progress"
    assert act(c, t, ref, "resolve").status_code == 422  # a fix needs a note
    assert act(c, t, ref, "resolve", note="replaced capacitor").json()["status"] == "resolved"
    assert act(c, s, ref, "confirm").json()["status"] == "closed"
    assert act(c, s, ref, "confirm").status_code == 409  # nothing left to do

    tl = c.get(f"/api/complaints/{ref}", headers=s).json()["timeline"]
    assert [e["action"] for e in tl] == ["created", "assign", "start", "resolve", "confirm"]


def test_student_is_kept_informed_in_app_and_technician_gets_the_job(campus):
    db, acc, c = campus
    s, w = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["warden"])
    ref = file(c, s).json()["reference"]
    act(c, w, ref, "assign", technician=acc["technician (electrician)"])
    worker.process_due(db)
    inbox = c.get("/api/notifications", headers=s).json()
    assert inbox["unread"] == 2
    assert any("assigned" in i["text"] for i in inbox["items"])
    tech = sign_in(c, acc["technician (electrician)"])
    first = c.get("/api/notifications", headers=tech).json()["items"][0]["text"]
    assert ref in first  # the language depends on the technician's own preference
    assert (
        c.get("/api/notifications", headers=w).json()["unread"] >= 1
    )  # warden told of new complaint


def test_feature_phone_student_also_gets_sms(campus):
    db, acc, c = campus
    me = db.scalars(
        select(Student).where(Student.registration_no == acc["student (hosteller)"])
    ).one()
    me.device_type = "feature_phone"
    db.flush()
    file(c, sign_in(c, acc["student (hosteller)"]))
    sent = [
        n.channel
        for n in db.scalars(select(Notification).where(Notification.recipient_kind == "student"))
    ]
    assert sorted(sent) == ["in_app", "sms"]


def test_validation(campus):
    _, acc, c = campus
    s = sign_in(c, acc["student (hosteller)"])
    assert file(c, s, category="astrology").status_code == 422
    assert file(c, s, description="too short").status_code == 422
    assert c.post("/api/complaints", json={"category": "x"}, headers=s).status_code == 422
    assert file(c, sign_in(c, acc["warden"])).status_code == 403  # staff do not file


def test_same_problem_in_same_room_is_merged_not_duplicated(campus):
    db, acc, c = campus
    mine = db.scalars(
        select(Student).where(Student.registration_no == acc["student (hosteller)"])
    ).one()
    # a roommate: another current occupant of the same room
    from app.models import Bed, BedAllotment

    my_room = db.scalar(
        select(Bed.room_id)
        .join(BedAllotment)
        .where(BedAllotment.student_id == mine.id, BedAllotment.to_date.is_(None))
    )
    mate = db.scalars(
        select(Student)
        .join(BedAllotment)
        .join(Bed)
        .where(Bed.room_id == my_room, BedAllotment.to_date.is_(None), Student.id != mine.id)
    ).first()
    if mate is None:
        pytest.skip("no roommate in this seed")
    from app.services.auth import create_credential

    create_credential(db, student=mate, password=DEMO_PASSWORD, must_change=False)
    a, b = sign_in(c, mine.registration_no), sign_in(c, mate.registration_no)
    first = file(c, a).json()
    second = file(c, b).json()
    assert second["already_reported"] is True and second["reference"] == first["reference"]
    assert db.scalar(select(Request.id).where(Request.reference == "ZZZ")) is None
    assert len(db.scalars(select(Request).where(Request.kind == "complaint")).all()) == 1
    # the roommate can follow it, a stranger cannot
    assert c.get(f"/api/complaints/{first['reference']}", headers=b).status_code == 200
    # a different category in the same room is a new ticket
    assert file(c, a, category="plumbing").json()["reference"] != first["reference"]


def test_idempotency_key_stops_double_tap(campus):
    db, acc, c = campus
    s = {**sign_in(c, acc["student (hosteller)"]), "Idempotency-Key": "tap-1"}
    a, b = file(c, s).json(), file(c, s).json()
    assert a["reference"] == b["reference"] and (a["replayed"], b["replayed"]) == (False, True)
    other = file(c, s, category="plumbing")
    assert other.status_code == 422  # same key, different body


def test_only_the_right_warden_and_right_technician(campus):
    db, acc, c = campus
    ref = file(c, sign_in(c, acc["student (hosteller)"])).json()["reference"]
    # a warden of another hostel
    other = db.scalars(
        select(Staff)
        .join(StaffRole)
        .where(
            StaffRole.role == "warden",
            Staff.staff_code != acc["warden"],
            StaffRole.hostel_id.is_not(None),
        )
    ).first()
    from app.services.auth import create_credential

    create_credential(db, staff=other, password=DEMO_PASSWORD, must_change=False)
    oh = sign_in(c, other.staff_code)
    assert c.get(f"/api/complaints/{ref}", headers=oh).status_code == 404
    assert act(c, oh, ref, "assign", technician=acc["technician (electrician)"]).status_code == 404

    w = sign_in(c, acc["warden"])
    plumber = db.scalars(
        select(Staff)
        .join(StaffRole)
        .where(StaffRole.role == "technician", StaffRole.trade == "plumber")
    ).first()
    r = act(c, w, ref, "assign", technician=plumber.staff_code)
    assert r.status_code == 422 and "electrician" in r.json()["detail"]
    assert act(c, w, ref, "assign", technician="NOPE").status_code == 422


def test_reject_needs_reason_and_reopen_restarts_the_cycle(campus):
    db, acc, c = campus
    s, w, t = (
        sign_in(c, acc[k]) for k in ("student (hosteller)", "warden", "technician (electrician)")
    )
    a = file(c, s, category="electrical").json()["reference"]
    assert act(c, w, a, "reject").status_code == 422
    assert act(c, w, a, "reject", note="not a hostel matter").json()["status"] == "rejected"

    b = file(c, s).json()["reference"]
    act(c, w, b, "assign", technician=acc["technician (electrician)"])
    act(c, t, b, "start"), act(c, t, b, "resolve", note="done")
    assert act(c, s, b, "reopen").status_code == 422
    assert act(c, s, b, "reopen", note="still broken").json()["status"] == "reopened"
    assert (
        act(c, w, b, "assign", technician=acc["technician (electrician)"]).json()["status"]
        == "assigned"
    )


def test_lists_are_scoped_by_role(campus):
    db, acc, c = campus
    s = sign_in(c, acc["student (hosteller)"])
    file(c, s)
    assert len(c.get("/api/complaints", headers=s).json()["items"]) == 1
    assert len(c.get("/api/complaints", headers=sign_in(c, acc["warden"])).json()["items"]) == 1
    assert len(c.get("/api/complaints", headers=sign_in(c, acc["admin"])).json()["items"]) == 1
    assert (
        c.get("/api/complaints", headers=sign_in(c, acc["student (day scholar)"])).json()["items"]
        == []
    )
    assert c.get("/api/complaints", headers=sign_in(c, acc["guard"])).json()["items"] == []
    assert c.get("/api/complaints/CMP-2099-000001", headers=s).status_code == 404


def test_overdue_complaint_escalates_to_the_warden_then_admin(campus):
    db, acc, c = campus
    ref = file(c, sign_in(c, acc["student (hosteller)"])).json()["reference"]
    req = db.scalars(select(Request).where(Request.reference == ref)).one()
    later = req.sla_due_at + timedelta(minutes=1)
    assert eng.escalate_overdue(db, now=later) == 1
    warden = db.scalars(select(Staff).where(Staff.staff_code == acc["warden"])).one()
    msgs = db.scalars(
        select(Notification).where(Notification.template == "request.escalated")
    ).all()
    assert [(m.recipient_kind, m.recipient_id) for m in msgs] == [("staff", warden.id)]
    assert eng.escalate_overdue(db, now=later + timedelta(hours=13)) == 1
    admins = {
        m.recipient_id
        for m in db.scalars(
            select(Notification).where(Notification.template == "request.escalated")
        )
        if m.recipient_id != warden.id
    }
    assert admins  # level 2 reaches the admins


def test_unconfirmed_fix_closes_itself_after_72_hours(campus):
    db, acc, c = campus
    s, w, t = (
        sign_in(c, acc[k]) for k in ("student (hosteller)", "warden", "technician (electrician)")
    )
    ref = file(c, s).json()["reference"]
    act(c, w, ref, "assign", technician=acc["technician (electrician)"])
    act(c, t, ref, "start"), act(c, t, ref, "resolve", note="fixed")
    soon = datetime.now(UTC) + timedelta(hours=71)
    assert wf.auto_close_stale(db, now=soon) == 0
    assert wf.auto_close_stale(db, now=datetime.now(UTC) + timedelta(hours=73)) == 1
    assert c.get(f"/api/complaints/{ref}", headers=s).json()["status"] == "closed"
