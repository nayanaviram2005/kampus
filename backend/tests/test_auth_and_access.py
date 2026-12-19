from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api import auth as auth_api
from app.api.deps import get_session
from app.main import app
from app.models import AuthSession, Bed, BedAllotment, Block, Room, Staff, Student
from app.security.passwords import hash_password, verify_password
from app.security.ratelimit import RateLimiter
from app.seed.demo import DEMO_PASSWORD, seed_demo_accounts
from app.seed.generate import seed_database
from app.services import auth

TODAY = date(2026, 12, 6)


@pytest.fixture
def campus(db):
    seed_database(db, today=TODAY, scale=0.15)
    accounts = dict(seed_demo_accounts(db))
    db.flush()
    return db, accounts


@pytest.fixture
def client(campus):
    db, _ = campus
    app.dependency_overrides[get_session] = lambda: db
    auth_api.limiter = RateLimiter(1000)
    yield TestClient(app)
    app.dependency_overrides.clear()


def sign_in(client, login_id, password=DEMO_PASSWORD):
    r = client.post("/api/auth/login", json={"identifier": login_id, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_password_hashing_roundtrip_and_salting():
    a, b = hash_password("correct horse"), hash_password("correct horse")
    assert a != b and verify_password("correct horse", a)
    assert not verify_password("wrong", a)
    assert not verify_password("x", "garbage") and not verify_password("x", "scrypt$1$2")


def test_rate_limiter_blocks_then_recovers():
    now = [0.0]
    lim = RateLimiter(2, 60, clock=lambda: now[0])
    assert lim.allow("a") and lim.allow("a") and not lim.allow("a")
    assert lim.allow("b")
    now[0] = 61
    assert lim.allow("a")


def test_login_failure_is_generic_and_lockout_kicks_in(campus):
    db, accounts = campus
    regno = accounts["student (hosteller)"]
    for _ in range(5):
        with pytest.raises(auth.AuthError):
            auth.login(db, regno, "nope-nope")
    with pytest.raises(auth.AuthError):  # now locked, even with the right password
        auth.login(db, regno, DEMO_PASSWORD)
    with pytest.raises(auth.AuthError):  # unknown account fails the same way
        auth.login(db, "9999999999", "whatever")


def test_odia_digits_work_for_login(campus):
    db, accounts = campus
    odia = str.maketrans("0123456789", "୦୧୨୩୪୫୬୭୮୯")
    regno = accounts["student (hosteller)"].translate(odia)
    token, principal = auth.login(db, regno, DEMO_PASSWORD)
    assert principal.kind == "student" and token


def test_token_is_stored_hashed_and_logout_revokes(campus):
    db, accounts = campus
    token, _ = auth.login(db, accounts["warden"], DEMO_PASSWORD)
    stored = db.scalars(select(AuthSession.token_hash)).all()
    assert token not in stored and len(stored[0]) == 64
    assert auth.authenticate(db, token)
    auth.logout(db, token)
    assert auth.authenticate(db, token) is None


def test_expired_session_is_rejected(campus):
    db, accounts = campus
    token, _ = auth.login(db, accounts["warden"], DEMO_PASSWORD)
    row = db.scalars(select(AuthSession)).one()
    row.expires_at = row.created_at - timedelta(seconds=1)
    db.flush()
    assert auth.authenticate(db, token) is None


def test_changing_password_revokes_other_sessions_and_enforces_strength(campus):
    db, accounts = campus
    token, principal = auth.login(db, accounts["warden"], DEMO_PASSWORD)
    with pytest.raises(auth.WeakPasswordError):
        auth.set_password(db, principal, "12345678")
    auth.set_password(db, principal, "a-much-better-one")
    assert auth.authenticate(db, token) is None
    assert auth.login(db, accounts["warden"], "a-much-better-one")


def test_role_removed_today_stops_working_today(campus):
    db, accounts = campus
    token, _ = auth.login(db, accounts["guard"], DEMO_PASSWORD)
    staff = db.scalars(select(Staff).where(Staff.staff_code == accounts["guard"])).one()
    for role in list(staff.roles):
        db.delete(role)
    db.flush()
    db.expire_all()  # a real request opens a fresh session; mimic that
    assert auth.authenticate(db, token).roles == frozenset()


def test_api_requires_a_token(client):
    assert client.get("/api/students/2301289001").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_api_login_rate_limit(campus):
    db, accounts = campus
    app.dependency_overrides[get_session] = lambda: db
    auth_api.limiter = RateLimiter(3)
    c = TestClient(app)
    codes = [
        c.post("/api/auth/login", json={"identifier": "x", "password": "y"}).status_code
        for _ in range(5)
    ]
    app.dependency_overrides.clear()
    assert codes == [401, 401, 401, 429, 429]


def test_first_login_must_change_password(campus, client):
    db, accounts = campus
    staff = db.scalars(select(Staff).where(Staff.staff_code == accounts["clerk"])).one()
    cred = (
        staff.id
        and db.scalars(select(auth.Credential).where(auth.Credential.staff_id == staff.id)).one()
    )
    cred.must_change = True
    db.flush()
    h = sign_in(client, accounts["clerk"])
    assert client.get("/api/students/2301289001", headers=h).status_code == 403
    assert (
        client.post(
            "/api/auth/password", headers=h, json={"new_password": "fresh-secret-9"}
        ).status_code
        == 200
    )


def _hosteller_with_context(db):
    s = db.scalars(
        select(Student)
        .join(BedAllotment)
        .where(BedAllotment.to_date.is_(None))
        .order_by(Student.registration_no)
        .limit(1)
    ).one()
    return s


def test_student_sees_self_but_everyone_else_is_not_found(campus, client):
    db, accounts = campus
    me = accounts["student (hosteller)"]
    other = db.scalars(select(Student.registration_no).where(Student.registration_no != me)).first()
    h = sign_in(client, me)
    mine = client.get(f"/api/students/{me}", headers=h).json()
    assert {"identity", "finance", "guardians", "residence"} <= mine.keys()
    assert mine["identity"]["date_of_birth"]
    assert client.get(f"/api/students/{other}", headers=h).status_code == 404
    assert client.get("/api/students/9999999999", headers=h).status_code == 404  # same answer
    assert client.get("/api/staff/" + accounts["warden"], headers=h).status_code == 404


def test_guard_sees_a_name_and_nothing_else(campus, client):
    _, accounts = campus
    body = client.get(
        f"/api/students/{accounts['student (hosteller)']}",
        headers=sign_in(client, accounts["guard"]),
    ).json()
    assert set(body) == {"registration_no", "identity"}, body
    assert set(body["identity"]) == {"full_name"}


def test_proctor_sees_own_wards_without_dob_and_not_other_students(campus, client):
    db, accounts = campus
    ward = accounts["student (hosteller)"]
    h = sign_in(client, accounts["proctor"])
    body = client.get(f"/api/students/{ward}", headers=h).json()
    assert "date_of_birth" not in body["identity"] and "guardians" in body
    assert "finance" not in body
    stranger = db.scalars(
        select(Student.registration_no).where(
            Student.proctor_id
            != db.scalars(select(Staff.id).where(Staff.staff_code == accounts["proctor"])).one()
        )
    ).first()
    assert client.get(f"/api/students/{stranger}", headers=h).status_code == 404


def test_warden_sees_only_students_living_in_their_hostel(campus, client):
    db, accounts = campus
    warden = db.scalars(select(Staff).where(Staff.staff_code == accounts["warden"])).one()
    hostel_id = next(r.hostel_id for r in warden.roles if r.role == "warden")
    inside = db.scalars(
        select(Student.registration_no)
        .join(BedAllotment)
        .join(Bed)
        .join(Room)
        .join(Block)
        .where(BedAllotment.to_date.is_(None), Block.hostel_id == hostel_id)
        .limit(1)
    ).first()
    outside = db.scalars(
        select(Student.registration_no)
        .join(BedAllotment)
        .join(Bed)
        .join(Room)
        .join(Block)
        .where(BedAllotment.to_date.is_(None), Block.hostel_id != hostel_id)
        .limit(1)
    ).first()
    h = sign_in(client, accounts["warden"])
    seen = client.get(f"/api/students/{inside}", headers=h).json()
    assert "residence" in seen and "finance" not in seen
    assert "date_of_birth" not in seen["identity"]
    assert client.get(f"/api/students/{outside}", headers=h).status_code == 404


def test_accounts_sees_finance_but_not_residence_and_clerk_not_finance(campus, client):
    _, accounts = campus
    regno = accounts["student (hosteller)"]
    acc = client.get(f"/api/students/{regno}", headers=sign_in(client, accounts["accounts"])).json()
    assert "finance" in acc and "residence" not in acc and "guardians" not in acc
    clerk = client.get(f"/api/students/{regno}", headers=sign_in(client, accounts["clerk"])).json()
    assert "finance" not in clerk and "date_of_birth" in clerk["identity"]


def test_admin_sees_everything_and_staff_directory_is_trimmed_for_others(campus, client):
    _, accounts = campus
    regno = accounts["student (hosteller)"]
    admin = client.get(f"/api/students/{regno}", headers=sign_in(client, accounts["admin"])).json()
    assert {"identity", "derived", "academic", "residence", "guardians", "finance"} <= admin.keys()
    target = accounts["warden"]
    full = client.get(f"/api/staff/{target}", headers=sign_in(client, accounts["admin"])).json()
    trimmed = client.get(f"/api/staff/{target}", headers=sign_in(client, accounts["guard"])).json()
    assert "roles" in full and "roles" not in trimmed and trimmed["full_name"]
