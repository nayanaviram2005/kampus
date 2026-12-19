from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api import auth as auth_api
from app.api import home as home_api
from app.api.deps import get_session
from app.config import settings
from app.main import app
from app.models import Request, RequestEvent, SmsMessage, Staff, StaffRole, Student
from app.security.ratelimit import RateLimiter
from app.seed.demo import DEMO_PASSWORD, seed_demo_accounts
from app.seed.generate import seed_database
from app.services import smscmd

TODAY = datetime.now(UTC).date()
DESC = "the ceiling fan in my room stopped working since last night"
IST = timedelta(hours=5, minutes=30)


@pytest.fixture
def campus(db):
    seed_database(db, today=TODAY, scale=0.15)
    accounts = dict(seed_demo_accounts(db))
    db.flush()
    app.dependency_overrides[get_session] = lambda: db
    auth_api.limiter = RateLimiter(10_000)
    home_api.sms_limiter = RateLimiter(10_000)
    yield db, accounts, TestClient(app)
    app.dependency_overrides.clear()


def sign_in(c, login):
    r = c.post("/api/auth/login", json={"identifier": login, "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def unique_mobile(db, student, digits="9000000011"):
    student.mobile = digits
    db.flush()
    return digits


def morning():
    """10:00 Indian time today, so a day-out always ends before curfew."""
    ist_day = (datetime.now(UTC) + IST).date()
    return datetime(ist_day.year, ist_day.month, ist_day.day, 10, 0, tzinfo=UTC) - IST


def test_every_command_works_for_a_registered_number(campus):
    db, acc, c = campus
    me = db.scalar(select(Student).where(Student.registration_no == acc["student (hosteller)"]))
    mobile = unique_mobile(db, me)

    assert "STATUS" in smscmd.handle(db, mobile, "help")
    assert smscmd.handle(db, mobile, "STATUS") == "No request found."

    r = smscmd.handle(db, mobile, f"COMPLAIN electrical {DESC}")
    assert r.startswith("Complaint CMP-") and "received" in r
    ref = r.split()[1]
    number = ref.rsplit("-", 1)[-1].lstrip("0")

    assert smscmd.handle(db, mobile, f"STATUS {number}") == f"{ref}: submitted"
    assert ref in smscmd.handle(db, mobile, "status")

    r = smscmd.handle(db, mobile, "PASS 2", now=morning())
    assert r.startswith("Pass GPS-") and "2 hours" in r

    assert smscmd.handle(db, mobile, f"CANCEL {number}") == f"{ref} withdrawn."
    assert smscmd.handle(db, mobile, f"STATUS {number}") == f"{ref}: withdrawn"


def test_bad_input_gets_a_helpful_reply_and_never_an_error(campus):
    db, acc, c = campus
    me = db.scalar(select(Student).where(Student.registration_no == acc["student (hosteller)"]))
    mobile = unique_mobile(db, me)
    assert "Types:" in smscmd.handle(db, mobile, "COMPLAIN fan broken")
    assert "PASS 2" in smscmd.handle(db, mobile, "PASS")
    assert "PASS 2" in smscmd.handle(db, mobile, "PASS 99")
    assert "CANCEL 1234" in smscmd.handle(db, mobile, "CANCEL")
    assert "not understood" in smscmd.handle(db, mobile, "DANCE")
    assert len(smscmd.handle(db, mobile, "STATUS " + "9" * 3000)) <= 300
    # the pass is refused with the reason, not an exception, when it cannot be granted
    late = morning().replace(hour=15)  # 20:30 IST, after curfew for a 2-hour day-out
    assert smscmd.handle(db, mobile, "PASS 2", now=late).startswith("Sorry")


def test_unknown_and_shared_numbers_are_refused(campus):
    db, acc, c = campus
    assert "not registered" in smscmd.handle(db, "9111111111", "STATUS")
    a, b = db.scalars(select(Student).order_by(Student.id).limit(2)).all()
    a.mobile = b.mobile = "9222222222"
    db.flush()
    # an SMS has no password, so a number two students share must not act for either of them
    assert "not registered" in smscmd.handle(db, "9222222222", f"COMPLAIN other {DESC}")
    assert not db.scalars(select(Request)).all()


def test_inbound_webhook_replies_once_per_message_id(campus):
    db, acc, c = campus
    me = db.scalar(select(Student).where(Student.registration_no == acc["student (hosteller)"]))
    mobile = unique_mobile(db, me)
    body = {"from_mobile": "+91" + mobile, "text": f"COMPLAIN plumbing {DESC}", "message_id": "m-1"}
    first = c.post("/api/sms/inbound", json=body).json()
    again = c.post("/api/sms/inbound", json=body).json()
    assert first["reply"] == again["reply"] and again["replayed"] is True
    assert len(db.scalars(select(Request)).all()) == 1
    assert db.scalars(select(SmsMessage).where(SmsMessage.to_mobile == mobile)).first()


def test_inbound_webhook_needs_the_provider_secret_outside_development(campus, monkeypatch):
    db, acc, c = campus
    monkeypatch.setattr(settings, "app_env", "production")
    body = {"from_mobile": "9000000000", "text": "HELP"}
    assert c.post("/api/sms/inbound", json=body).status_code == 404
    monkeypatch.setattr(settings, "sms_webhook_secret", "s3cret-value")
    assert c.post("/api/sms/inbound", json=body).status_code == 404
    bad = {"X-Gateway-Secret": "wrong"}
    assert c.post("/api/sms/inbound", json=body, headers=bad).status_code == 404
    ok = {"X-Gateway-Secret": "s3cret-value"}
    assert c.post("/api/sms/inbound", json=body, headers=ok).status_code == 200


def test_a_warden_files_for_a_student_in_their_own_hostel(campus):
    db, acc, c = campus
    reg = acc["student (hosteller)"]
    w = sign_in(c, acc["warden"])
    r = c.post(
        "/api/complaints",
        json={"category": "electrical", "description": DESC, "on_behalf_of": reg},
        headers=w,
    )
    assert r.status_code == 201, r.text
    req = db.scalar(select(Request).where(Request.reference == r.json()["reference"]))
    student = db.scalar(select(Student).where(Student.registration_no == reg))
    assert req.requester_student_id == student.id
    assert req.payload["filed_by"] == acc["warden"]
    first = db.scalars(select(RequestEvent).where(RequestEvent.request_id == req.id)).first()
    assert first.actor_key == acc["warden"] and first.actor_kind == "staff"

    # and a gate pass the same way
    start = datetime.now(UTC) + timedelta(minutes=2)
    g = c.post(
        "/api/gatepasses",
        json={
            "type": "emergency", "from_at": start.isoformat(),
            "to_at": (start + timedelta(hours=2)).isoformat(),
            "destination": "District hospital", "reason": "Family emergency", "on_behalf_of": reg,
        },
        headers=w,
    )  # fmt: skip
    assert g.status_code == 201, g.text
    gp = db.scalar(select(Request).where(Request.reference == g.json()["reference"]))
    assert gp.requester_student_id == student.id and gp.payload["filed_by"] == acc["warden"]


def test_nobody_else_can_file_for_a_student(campus):
    db, acc, c = campus
    reg = acc["student (hosteller)"]
    body = {"category": "other", "description": DESC, "on_behalf_of": reg}

    # a student cannot file for another student
    s = sign_in(c, acc["student (day scholar)"])
    assert c.post("/api/complaints", json=body, headers=s).status_code == 404

    # a warden of a different hostel cannot either, and learns nothing about the student
    mine = db.scalar(select(Staff).where(Staff.staff_code == acc["warden"]))
    hostel = next(r.hostel_id for r in mine.roles if r.role == "warden")
    other = db.scalars(
        select(Staff)
        .join(StaffRole)
        .where(StaffRole.role == "warden", StaffRole.hostel_id != hostel)
        .limit(1)
    ).first()
    from app.services.auth import create_credential

    create_credential(db, staff=other, password=DEMO_PASSWORD, must_change=False)
    db.flush()
    o = sign_in(c, other.staff_code)
    assert c.post("/api/complaints", json=body, headers=o).status_code == 404
    nobody = {**body, "on_behalf_of": "0000000000"}
    assert c.post("/api/complaints", json=nobody, headers=o).status_code == 404
    assert not db.scalars(select(Request)).all()
