from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api import auth as auth_api
from app.api import certificates as cert_api
from app.api.deps import get_session
from app.config import settings
from app.main import app
from app.security.ratelimit import RateLimiter
from app.seed.demo import DEMO_PASSWORD, seed_demo_accounts
from app.seed.generate import seed_database

DESC = "the ceiling fan in my room stopped working since last night"


@pytest.fixture
def campus(db, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    seed_database(db, today=datetime.now(UTC).date(), scale=0.15)
    accounts = dict(seed_demo_accounts(db))
    db.flush()
    app.dependency_overrides[get_session] = lambda: db
    auth_api.limiter = RateLimiter(10_000)
    cert_api.verify_limiter = RateLimiter(10_000)
    yield db, accounts, TestClient(app)
    app.dependency_overrides.clear()


def sign_in(c, login):
    r = c.post("/api/auth/login", json={"identifier": login, "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def image(fmt="JPEG", size=(2400, 1800)):
    buf = BytesIO()
    img = Image.new("RGB", size, (120, 90, 200))
    exif = Image.Exif()
    exif[0x010F] = "SecretPhoneMaker"
    img.save(buf, fmt, exif=exif) if fmt == "JPEG" else img.save(buf, fmt)
    return buf.getvalue()


def complaint(c, h):
    r = c.post("/api/complaints", json={"category": "electrical", "description": DESC}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["reference"]


def test_photo_is_checked_shrunk_and_stripped_of_metadata(campus):
    db, acc, c = campus
    s = sign_in(c, acc["student (hosteller)"])
    ref = complaint(c, s)
    r = c.post(f"/api/complaints/{ref}/photos", files={"file": ("a.jpg", image(), "image/jpeg")},
               headers=s)  # fmt: skip
    assert r.status_code == 201, r.text
    pid = r.json()["photos"][0]
    assert c.get(f"/api/complaints/{ref}", headers=s).json()["photos"] == [pid]

    got = c.get(f"/api/complaints/{ref}/photos/{pid}", headers=s)
    assert got.status_code == 200 and got.headers["content-type"] == "image/jpeg"
    img = Image.open(BytesIO(got.content))
    assert max(img.size) <= 1600
    assert b"SecretPhoneMaker" not in got.content and not img.getexif()


def test_bad_photos_are_refused(campus):
    db, acc, c = campus
    s = sign_in(c, acc["student (hosteller)"])
    ref = complaint(c, s)
    url = f"/api/complaints/{ref}/photos"

    def send(data, name="a.jpg"):
        return c.post(url, files={"file": (name, data, "image/jpeg")}, headers=s)

    assert send(b"<script>alert(1)</script>").status_code == 422  # not an image at all
    assert send(b"GIF89a" + b"0" * 50).status_code == 422
    assert send(b"").status_code == 422
    assert send(b"x" * (settings_max() + 10)).status_code == 422
    for _ in range(3):
        assert send(image(size=(300, 200))).status_code == 201
    assert send(image(size=(300, 200))).status_code == 422  # at most three


def settings_max():
    from app.services.photos import MAX_BYTES

    return MAX_BYTES


def test_photos_are_private_to_people_who_can_see_the_complaint(campus):
    db, acc, c = campus
    s = sign_in(c, acc["student (hosteller)"])
    ref = complaint(c, s)
    pid = c.post(f"/api/complaints/{ref}/photos", files={"file": ("a.jpg", image(), "image/jpeg")},
                 headers=s).json()["photos"][0]  # fmt: skip
    other = sign_in(c, acc["student (day scholar)"])
    assert c.get(f"/api/complaints/{ref}/photos/{pid}", headers=other).status_code == 404
    assert c.post(f"/api/complaints/{ref}/photos", files={"file": ("a.jpg", image(), "image/jpeg")},
                  headers=other).status_code == 404  # fmt: skip
    w = sign_in(c, acc["warden"])
    assert c.get(f"/api/complaints/{ref}/photos/{pid}", headers=w).status_code == 200
    assert c.get(f"/api/complaints/{ref}/photos/{'a' * 32}", headers=s).status_code == 404
    assert c.get(f"/api/complaints/{ref}/photos/..%2F..%2Fx", headers=s).status_code == 404


def test_issued_certificate_downloads_as_a_pdf(campus):
    db, acc, c = campus
    s, clerk = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["clerk"])
    ref = c.post("/api/certificates", json={"type": "bonafide", "purpose": "Education loan"},
                 headers=s).json()["reference"]  # fmt: skip
    assert c.get(f"/api/certificates/{ref}/pdf", headers=s).status_code == 409
    for action in ("take", "issue_direct"):
        r = c.post(f"/api/certificates/{ref}/actions", json={"action": action}, headers=clerk)
        assert r.status_code == 200, r.text
    r = c.get(f"/api/certificates/{ref}/pdf", headers=s)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF") and len(r.content) > 1500
    other = sign_in(c, acc["student (day scholar)"])
    assert c.get(f"/api/certificates/{ref}/pdf", headers=other).status_code == 404


def test_warden_approves_many_passes_at_once_and_each_is_judged_alone(campus):
    db, acc, c = campus
    reg = acc["student (hosteller)"]
    w = sign_in(c, acc["warden"])
    refs = []
    for i in range(2):
        start = datetime.now(UTC) + timedelta(days=i + 1, minutes=5)
        r = c.post(
            "/api/gatepasses",
            json={
                "type": "emergency", "from_at": start.isoformat(),
                "to_at": (start + timedelta(hours=2)).isoformat(),
                "destination": "District hospital", "reason": "Family emergency",
                "on_behalf_of": reg,
            },
            headers=w,
        )  # fmt: skip
        assert r.status_code == 201, r.text
        refs.append(r.json()["reference"])

    everything = {"references": [*refs, "GPS-2026-999999", refs[0]]}
    out = c.post("/api/gatepasses/bulk-approve", json=everything, headers=w).json()
    ok = {x["reference"]: x["ok"] for x in out["results"]}
    assert ok[refs[0]] and ok[refs[1]] and not ok["GPS-2026-999999"]
    assert out["approved"] == 2 and len(out["results"]) == 3  # duplicates counted once
    again = c.post("/api/gatepasses/bulk-approve", json={"references": refs}, headers=w).json()
    assert again["approved"] == 0  # already decided

    s = sign_in(c, reg)
    assert c.post("/api/gatepasses/bulk-approve", json={"references": refs},
                  headers=s).status_code == 403  # fmt: skip


def test_student_csv_import_reports_bad_rows_and_never_overwrites(campus):
    from app.importer import import_students
    from app.models import Student

    db, acc, c = campus
    good = {
        "registration_no": "2399289001", "full_name": "Test Student", "date_of_birth": "17/08/2005",
        "gender": "f", "mobile": "+91 94370 12345", "college_email": "t1@students.example",
        "branch_code": "cse", "residence_type": "Day scholar", "permanent_address": "Bhubaneswar",
    }  # fmt: skip
    rows = [
        good,
        {
            **good,
            "registration_no": "2399289002",
            "college_email": "t2@students.example",
            "mobile": "123",
        },  # fmt: skip
        {**good, "registration_no": "12345", "college_email": "t3@students.example"},
        {
            **good,
            "registration_no": "2399289004",
            "college_email": "t4@students.example",
            "branch_code": "XYZ",
        },  # fmt: skip
        {**good, "registration_no": "2399289005"},  # same email as the first row
        {**good, "registration_no": acc["student (hosteller)"], "college_email": "t6@x.example"},
        {**good, "registration_no": "2399289007", "college_email": "t7@x.example", "full_name": ""},
    ]
    dry = import_students(db, rows, commit=False)
    assert dry.loaded == 1 and len(dry.problems) == 6
    assert db.query(Student).filter_by(registration_no="2399289001").count() == 0

    done = import_students(db, rows, commit=True)
    assert done.loaded == 1
    s = db.query(Student).filter_by(registration_no="2399289001").one()
    assert s.mobile == "9437012345" and s.residence_type == "day_scholar"
    assert s.import_source == "csv-import" and s.gender == "F"
    assert [line for line, _ in done.problems] == [3, 4, 5, 6, 7, 8]
    again = import_students(db, rows[:1], commit=True)
    assert again.loaded == 0 and "already exists" in again.problems[0][1]


def test_student_activates_with_three_matching_facts_only_once(campus):
    from sqlalchemy import select

    from app.api import auth as auth_api
    from app.models import Student

    db, acc, c = campus
    auth_api.activate_limiter = RateLimiter(1000)
    auth_api.activate_by_student = RateLimiter(1000)
    stu = db.scalars(select(Student).where(Student.registration_no != acc["student (hosteller)"],
                                           Student.registration_no != acc["student (day scholar)"]
                                           ).limit(1)).one()  # fmt: skip
    ok = {
        "registration_no": stu.registration_no, "date_of_birth": stu.date_of_birth.isoformat(),
        "mobile_last4": stu.mobile[-4:], "password": "a-fresh-pass-2026",
    }  # fmt: skip
    wrong = [{**ok, "date_of_birth": "1999-01-01"}, {**ok, "mobile_last4": "0000"},
             {**ok, "registration_no": "9999999999"}]  # fmt: skip
    for body in wrong:
        r = c.post("/api/auth/activate", json=body)
        assert r.status_code == 403
    assert c.post("/api/auth/activate", json={**ok, "password": "short"}).status_code == 422
    assert c.post("/api/auth/activate", json=ok).status_code == 201
    r = c.post("/api/auth/login", json={"identifier": stu.registration_no,
                                        "password": ok["password"]})  # fmt: skip
    assert r.status_code == 200 and r.json()["must_change_password"] is False
    # already active: nobody can take the account over by activating again
    again = {**ok, "password": "another-pass-2026"}
    assert c.post("/api/auth/activate", json=again).status_code == 403


def test_activation_attempts_are_throttled_per_student(campus):
    from app.api import auth as auth_api

    db, acc, c = campus
    auth_api.activate_limiter = RateLimiter(1000)
    auth_api.activate_by_student = RateLimiter(5, window_seconds=3600)
    body = {"registration_no": "2301289777", "date_of_birth": "2000-01-01",
            "mobile_last4": "1234", "password": "a-fresh-pass-2026"}  # fmt: skip
    codes = [c.post("/api/auth/activate", json=body).status_code for _ in range(7)]
    assert codes[:5] == [403] * 5 and codes[5:] == [429, 429]


def test_security_headers_and_no_docs_in_production(campus, monkeypatch):
    db, acc, c = campus
    r = c.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY" and r.headers["cache-control"] == "no-store"
