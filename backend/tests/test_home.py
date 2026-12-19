from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import worker
from app.api import auth as auth_api
from app.api.deps import get_session
from app.config import settings
from app.main import app
from app.models import AppFlag, Notification, SmsMessage, Student
from app.notify.channels import sms_gateway
from app.security.ratelimit import RateLimiter
from app.seed.demo import DEMO_PASSWORD, seed_demo_accounts
from app.seed.generate import seed_database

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


def test_summary_names_the_person_and_needs_a_login(campus):
    db, acc, c = campus
    assert c.get("/api/me/summary").status_code == 401
    s = c.get("/api/me/summary", headers=sign_in(c, acc["student (hosteller)"])).json()
    assert s["kind"] == "student" and s["name"] and s["residence"] == "hosteller"
    w = c.get("/api/me/summary", headers=sign_in(c, acc["warden"])).json()
    assert w["kind"] == "staff" and "warden" in w["roles"] and w["designation"]


def test_a_student_sees_only_their_own_dues_and_staff_get_refused(campus):
    db, acc, c = campus
    h = sign_in(c, acc["student (hosteller)"])
    d = c.get("/api/dues", headers=h).json()
    assert d["outstanding"] == sum(i["balance"] for i in d["items"])
    assert all(i["balance"] <= i["due"] for i in d["items"])
    assert c.get("/api/dues", headers=sign_in(c, acc["warden"])).status_code == 403


def test_dashboard_counts_follow_what_the_role_can_see(campus):
    db, acc, c = campus
    s, w = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["warden"])
    assert c.get("/api/dashboard", headers=s).status_code == 403
    before = c.get("/api/dashboard", headers=w).json()
    r = c.post("/api/complaints", json={"category": "plumbing", "description": DESC}, headers=s)
    assert r.status_code == 201
    after = c.get("/api/dashboard", headers=w).json()
    assert after["kinds"]["complaints"]["open"] == before["kinds"]["complaints"]["open"] + 1
    assert after["open"] == before["open"] + 1
    assert sum(x["count"] for x in after["week"]) >= 1 and len(after["week"]) == 7
    assert after["open_complaints_by_category"].get("plumbing", 0) >= 1


def test_the_sms_gateway_switch_is_shared_through_the_database(campus):
    db, acc, c = campus
    assert c.post("/api/dev/sms/gateway", json={"up": False}).json() == {"gateway_up": False}
    assert db.get(AppFlag, "sms_down").value is True
    assert c.get("/api/dev/sms").json()["gateway_up"] is False

    # a feature-phone student's update cannot be delivered while the gateway is down...
    reg = acc["student (hosteller)"]
    student = db.scalar(select(Student).where(Student.registration_no == reg))
    student.device_type = "feature_phone"
    db.flush()
    h = sign_in(c, acc["student (hosteller)"])
    ref = c.post(
        "/api/complaints", json={"category": "other", "description": DESC}, headers=h
    ).json()["reference"]
    w = sign_in(c, acc["warden"])
    r = c.post(
        f"/api/complaints/{ref}/actions",
        json={"action": "assign", "technician": acc["technician (electrician)"]},
        headers=w,
    )
    assert r.status_code == 200, r.text
    later = datetime.now(UTC)
    worker.process_due(db, now=later)
    assert not db.scalars(select(SmsMessage)).all()
    sms = db.scalars(select(Notification).where(Notification.channel == "sms")).all()
    assert sms, "a feature-phone student should get an SMS"
    assert all(n.status == "pending" for n in sms)

    # ...and the retry delivers once it is back
    c.post("/api/dev/sms/gateway", json={"up": True})
    for n in sms:
        n.next_attempt_at = later
    db.flush()
    c.post("/api/dev/tick")
    assert c.get("/api/dev/sms", params={"mobile": student.mobile}).json()["items"]


def test_dev_tools_do_not_exist_outside_development(campus, monkeypatch):
    db, acc, c = campus
    monkeypatch.setattr(settings, "app_env", "production")
    for method, url in (("get", "/api/dev/sms"), ("post", "/api/dev/tick")):
        assert getattr(c, method)(url).status_code == 404
    assert c.post("/api/dev/sms/gateway", json={"up": False}).status_code == 404


def test_dashboard_has_ageing_resolution_workload_and_repeat_rooms(campus):
    from datetime import timedelta
    from types import SimpleNamespace

    from app.seed.activity import seed_activity

    db, acc, c = campus
    seed_activity(db, 60)
    d = c.get("/api/dashboard", headers=sign_in(c, acc["admin"])).json()
    assert sum(d["ageing"].values()) == d["open"]
    res = d["resolution"]
    assert res["count"] > 0 and 0 < res["median_hours"] <= res["avg_hours"] * 3
    assert d["sla"]["open_overdue"] == d["overdue"]
    assert all(w["open"] >= 1 for w in d["workload"])
    assert d["repeat"]["categories"] and d["repeat"]["blocks"]
    cells = sum(sum(b["counts"]) for b in d["repeat"]["blocks"])
    assert cells == sum(b["total"] for b in d["repeat"]["blocks"])
    # a warden sees only their own hostel's block(s)
    w = c.get("/api/dashboard", headers=sign_in(c, acc["warden"])).json()
    assert w["total"] < d["total"]

    # the bucket edges
    from app.services import insights

    now = datetime.now(UTC)

    def fake(hours):
        return SimpleNamespace(status="submitted", created_at=now - timedelta(hours=hours))

    got = insights.ageing([fake(2), fake(30), fake(24 * 5), fake(24 * 9)], now)
    assert got == {"under_1d": 1, "1_3d": 1, "3_7d": 1, "over_7d": 1}
