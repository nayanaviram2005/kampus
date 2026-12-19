import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import worker
from app.api import auth as auth_api
from app.api.deps import get_session
from app.main import app
from app.models import (
    Branch,
    Notice,
    NoticeRecipient,
    Notification,
    SmsMessage,
    Staff,
    StaffRole,
    Student,
)  # fmt: skip
from app.security.ratelimit import RateLimiter
from app.seed.demo import DEMO_PASSWORD, seed_demo_accounts
from app.seed.generate import seed_database
from app.services import auth
from app.services import notices as svc

NOW = datetime.now(UTC)


@pytest.fixture
def api(db):
    seed_database(db, today=NOW.date(), scale=0.25)
    acc = dict(seed_demo_accounts(db))
    db.flush()
    app.dependency_overrides[get_session] = lambda: db
    auth_api.limiter = RateLimiter(10_000)
    yield db, acc, TestClient(app)
    app.dependency_overrides.clear()


def login(c, code):
    r = c.post("/api/auth/login", json={"identifier": code, "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


EVERYONE = {"students": {"everyone": True}}
CURRENT = Student.academic_status.in_(("active", "detained", "suspended"))


def send(c, h, audience=EVERYONE, **kw):
    body = {"title": "Library closed", "body": "The library is closed on Friday.",
            "audience": audience, "send_now": True, **kw}  # fmt: skip
    return c.post("/api/notices", json=body, headers=h)


def count(db, *where):
    return db.scalar(select(func.count()).select_from(Student).where(*where))


def test_everyone_and_filters_match_the_database(api):
    db, acc, c = api
    a = login(c, acc["admin"])
    assert c.post("/api/notices/preview", json=EVERYONE, headers=a).json()["students"] == count(
        db, Student.academic_status.in_(("active", "detained", "suspended"))
    )
    year = db.scalar(select(func.substr(Student.registration_no, 1, 2)).limit(1))
    r = c.post(
        "/api/notices/preview",
        json={"students": {"admission_years": [2000 + int(year)]}},
        headers=a,
    )
    assert r.json()["students"] == count(
        db, func.substr(Student.registration_no, 1, 2) == year, CURRENT
    )
    both = {"students": {"admission_years": [2000 + int(year)], "residence": "hosteller"}}
    r = c.post("/api/notices/preview", json=both, headers=a).json()
    assert r["students"] == count(
        db,
        func.substr(Student.registration_no, 1, 2) == year,
        Student.residence_type == "hosteller",
        CURRENT,
    )
    assert r["sample"]


def test_vague_or_malformed_audiences_are_refused(api):
    db, acc, c = api
    a = login(c, acc["admin"])
    assert c.post("/api/notices/preview", json={"students": {}}, headers=a).status_code == 422
    assert c.post("/api/notices/preview", json={}, headers=a).json() == {
        "students": 0,
        "staff": 0,
        "sample": [],
    }
    assert (
        c.post("/api/notices/preview", json={"students": {"surprise": 1}}, headers=a).status_code
        == 422
    )
    bad = {"students": {"registration_nos": ["not-a-number"]}}
    assert c.post("/api/notices/preview", json=bad, headers=a).status_code == 422
    one = {"students": {"registration_nos": [acc["student (hosteller)"]]}}
    assert c.post("/api/notices/preview", json=one, headers=a).json()["students"] == 1


def test_who_may_send(api):
    db, acc, c = api
    for who in ("guard", "technician (electrician)", "student (hosteller)"):
        assert send(c, login(c, acc[who])).status_code == 403
    assert send(c, login(c, acc["clerk"])).status_code == 201
    assert send(c, login(c, acc["admin"]), priority="urgent").status_code == 201
    assert send(c, login(c, acc["clerk"]), priority="urgent").status_code == 422


def test_a_warden_can_only_reach_their_own_hostel_even_if_they_ask_for_everyone(api):
    db, acc, c = api
    w = login(c, acc["warden"])
    warden = db.scalars(select(Staff).where(Staff.staff_code == acc["warden"])).one()
    hostel = next(r.hostel_id for r in warden.roles if r.role == "warden")
    from app.models import Bed, BedAllotment, Block, Room

    own = db.scalar(
        select(func.count(BedAllotment.student_id))
        .join(Bed, Bed.id == BedAllotment.bed_id).join(Room, Room.id == Bed.room_id)
        .join(Block, Block.id == Room.block_id)
        .where(BedAllotment.to_date.is_(None), Block.hostel_id == hostel)
    )  # fmt: skip
    got = c.post("/api/notices/preview", json=EVERYONE, headers=w).json()
    assert got["students"] <= own and 0 < got["students"]
    assert (
        c.post("/api/notices/preview", json={"staff": {"everyone": True}}, headers=w).json()[
            "staff"
        ]
        == 0
    )
    r = send(c, w)
    nid = r.json()["id"]
    recipients = db.scalars(
        select(NoticeRecipient.recipient_id).where(NoticeRecipient.notice_id == nid)
    ).all()
    assert len(recipients) == got["students"]


def test_an_hod_reaches_their_department_students_and_staff_only(api):
    db, acc, c = api
    h = login(c, acc["hod"])
    hod = db.scalars(select(Staff).where(Staff.staff_code == acc["hod"])).one()
    dept = next(r.department_id for r in hod.roles if r.role == "hod")
    got = c.post(
        "/api/notices/preview", json={**EVERYONE, "staff": {"everyone": True}}, headers=h
    ).json()
    assert got["students"] == count(
        db,
        Student.branch_id.in_(select(Branch.id).where(Branch.department_id == dept)),
        Student.academic_status.in_(("active", "detained", "suspended")),
    )
    assert got["staff"] == db.scalar(
        select(func.count())
        .select_from(Staff)
        .where(Staff.department_id == dept, Staff.status != "resigned")
    )


def test_publishing_notifies_in_the_right_language_and_channels(api):
    db, acc, c = api
    a = login(c, acc["admin"])
    r = send(c, a, title="Exam form open", title_or="ପରୀକ୍ଷା ଫର୍ମ ଖୋଲା", priority="important")
    nid = r.json()["id"]
    total = r.json()["audience_size"]
    assert total == db.scalar(select(func.count()).select_from(NoticeRecipient))
    inapp = db.scalars(
        select(Notification).where(
            Notification.template == "notice.new", Notification.channel == "in_app"
        )
    ).all()
    assert len(inapp) == total
    feature = count(
        db,
        Student.device_type != "smartphone",
        Student.academic_status.in_(("active", "detained", "suspended")),
    )
    sms = db.scalars(select(Notification).where(Notification.channel == "sms")).all()
    assert len(sms) == feature  # SMS only for people who cannot open the app
    worker.process_due(db, now=NOW + timedelta(minutes=1), limit=5000)
    texts = {m.body for m in db.scalars(select(SmsMessage))}
    assert texts <= {"New notice: Exam form open", "ନୂଆ ବିଜ୍ଞପ୍ତି: ପରୀକ୍ଷା ଫର୍ମ ଖୋଲା"}
    assert send(c, a).status_code == 201  # unrelated second notice is fine
    assert db.scalar(select(Notice.id).where(Notice.id == nid)) == nid


def test_urgent_goes_by_sms_to_everyone_and_publishing_twice_is_harmless(api):
    db, acc, c = api
    a = login(c, acc["admin"])
    r = send(c, a, priority="urgent", title="Fire drill now")
    nid, total = r.json()["id"], r.json()["audience_size"]
    assert (
        db.scalar(
            select(func.count()).select_from(Notification).where(Notification.channel == "sms")
        )
        == total
    )
    before = db.scalar(select(func.count()).select_from(Notification))
    assert c.post(f"/api/notices/{nid}/publish", headers=a).json()["status"] == "published"
    assert db.scalar(select(func.count()).select_from(Notification)) == before


def test_read_acknowledge_and_the_authors_view(api):
    db, acc, c = api
    a, s = login(c, acc["admin"]), login(c, acc["student (hosteller)"])
    nid = send(c, a, requires_ack=True).json()["id"]
    mine = c.get("/api/notices", headers=s).json()["items"]
    assert [n["id"] for n in mine] == [nid] and mine[0]["read"] is False
    assert "body" not in mine[0]

    st = c.get(f"/api/notices/{nid}/stats", headers=a).json()
    assert st["read"] == 0 and st["unread"] == st["sent"] and st["awaiting_ack"] == st["sent"]
    full = c.get(f"/api/notices/{nid}", headers=s).json()
    assert full["body"].startswith("The library") and full["read"] is True
    c.get("/api/notifications", headers=s)  # opening the inbox marks the ping delivered
    st = c.get(f"/api/notices/{nid}/stats", headers=a).json()
    assert st["read"] == 1 and st["delivered"] >= 1 and st["acknowledged"] == 0
    assert c.post(f"/api/notices/{nid}/acknowledge", headers=s).json()["acknowledged"] is True
    assert c.get(f"/api/notices/{nid}/stats", headers=a).json()["acknowledged"] == 1
    assert c.get("/api/notices?unread=true", headers=s).json()["items"] == []
    assert c.get("/api/notifications", headers=s).json()["unread"] == 0

    unread = c.get(f"/api/notices/{nid}/unread", headers=a).json()["items"]
    assert acc["student (hosteller)"] not in {u["registration_no"] for u in unread}
    assert len(unread) == min(200, st["unread"])  # the list is capped


def test_acknowledging_a_notice_that_asks_nothing_is_refused(api):
    db, acc, c = api
    nid = send(c, login(c, acc["admin"])).json()["id"]
    assert (
        c.post(
            f"/api/notices/{nid}/acknowledge", headers=login(c, acc["student (hosteller)"])
        ).status_code
        == 422
    )


def test_only_recipients_read_and_only_the_author_or_an_admin_manage(api):
    db, acc, c = api
    w = login(c, acc["warden"])
    nid = send(c, w).json()["id"]
    outsider = db.scalars(
        select(Student.registration_no)
        .where(
            ~Student.id.in_(
                select(NoticeRecipient.recipient_id).where(NoticeRecipient.notice_id == nid)
            )
        )
        .limit(1)
    ).first()
    from app.services.auth import create_credential

    create_credential(
        db,
        student=db.scalars(select(Student).where(Student.registration_no == outsider)).one(),
        password=DEMO_PASSWORD,
        must_change=False,
    )
    assert c.get(f"/api/notices/{nid}", headers=login(c, outsider)).status_code == 404
    assert c.get(f"/api/notices/{nid}/stats", headers=login(c, acc["hod"])).status_code == 404
    assert c.get(f"/api/notices/{nid}/stats", headers=login(c, acc["admin"])).status_code == 200
    assert (
        c.get(f"/api/notices/{nid}/stats", headers=login(c, acc["student (hosteller)"])).status_code
        == 404
    )
    assert c.post(f"/api/notices/{nid}/withdraw", headers=login(c, acc["hod"])).status_code == 404


def test_withdrawn_and_expired_notices_disappear_for_readers(api):
    db, acc, c = api
    a, s = login(c, acc["admin"]), login(c, acc["student (hosteller)"])
    gone = send(c, a).json()["id"]
    stale = send(c, a, expires_at=(NOW + timedelta(hours=1)).isoformat()).json()["id"]
    assert len(c.get("/api/notices", headers=s).json()["items"]) == 2
    c.post(f"/api/notices/{gone}/withdraw", headers=a)
    assert [n["id"] for n in c.get("/api/notices", headers=s).json()["items"]] == [stale]
    assert c.get(f"/api/notices/{gone}", headers=s).status_code == 404
    n = db.get(Notice, stale)
    n.expires_at = NOW - timedelta(minutes=1)
    db.flush()
    assert c.get("/api/notices", headers=s).json()["items"] == []
    assert c.post(f"/api/notices/{gone}/publish", headers=a).status_code == 422


def test_reminders_hit_only_unread_people_once_a_day(api):
    db, acc, c = api
    a, s = login(c, acc["admin"]), login(c, acc["student (hosteller)"])
    r = send(
        c,
        a,
        audience={
            "students": {
                "registration_nos": [acc["student (hosteller)"], acc["student (day scholar)"]]
            }
        },
    )
    nid = r.json()["id"]
    c.get(f"/api/notices/{nid}", headers=s)  # one of them reads it
    assert c.post(f"/api/notices/{nid}/remind", headers=a).json() == {"reminded": 1}
    assert c.post(f"/api/notices/{nid}/remind", headers=a).json() == {"reminded": 0}
    n = svc.remind(
        db, auth.login(db, acc["admin"], DEMO_PASSWORD)[1], nid, now=NOW + timedelta(hours=25)
    )
    assert n == 1


def test_scheduled_notice_goes_out_when_due_and_checks_the_authors_rights_then(api):
    db, acc, c = api
    w = login(c, acc["warden"])
    soon = (NOW + timedelta(hours=2)).isoformat()
    r = c.post(
        "/api/notices",
        headers=w,
        json={
            "title": "Hostel meeting",
            "body": "Meeting at 6pm in the common room.",
            "audience": EVERYONE,
            "publish_at": soon,
        },
    )
    assert r.status_code == 201 and r.json()["status"] == "scheduled"
    assert svc.publish_due(db, now=NOW) == 0
    assert svc.publish_due(db, now=NOW + timedelta(hours=3)) == 1
    assert db.get(Notice, r.json()["id"]).status == "published"

    r2 = c.post(
        "/api/notices",
        headers=w,
        json={
            "title": "Another one",
            "body": "Details to follow.",
            "audience": EVERYONE,
            "publish_at": soon,
        },
    )
    warden = db.scalars(select(Staff).where(Staff.staff_code == acc["warden"])).one()
    for role in db.scalars(
        select(StaffRole).where(StaffRole.staff_id == warden.id, StaffRole.role == "warden")
    ):
        db.delete(role)
    db.flush()
    db.expire_all()
    assert svc.publish_due(db, now=NOW + timedelta(hours=3)) == 0
    assert db.get(Notice, r2.json()["id"]).status == "draft"  # lost the right: held back, not sent


def test_idempotent_create_and_validation(api):
    db, acc, c = api
    a = {**login(c, acc["admin"]), "Idempotency-Key": "n1"}
    first, second = send(c, a).json(), send(c, a).json()
    assert first["id"] == second["id"] and second["replayed"] is True
    assert db.scalar(select(func.count()).select_from(Notice)) == 1
    b = login(c, acc["admin"])
    assert send(c, b, title="x").status_code == 422
    assert send(c, b, priority="loud").status_code == 422
    assert send(c, b, expires_at=(NOW - timedelta(days=1)).isoformat()).status_code == 422
    nobody = {"students": {"registration_nos": ["9999999999"]}}
    assert send(c, b, audience=nobody).status_code == 422  # empty audience


def test_sending_to_the_whole_campus_is_fast(api):
    db, acc, c = api
    a = login(c, acc["admin"])
    started = time.perf_counter()
    r = send(c, a, priority="important")
    elapsed = time.perf_counter() - started
    assert r.status_code == 201 and r.json()["audience_size"] > 400
    assert elapsed < 5
