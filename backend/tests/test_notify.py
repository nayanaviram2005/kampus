import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import worker
from app.api import auth as auth_api
from app.api.deps import get_session
from app.db import engine
from app.main import app
from app.models import Guardian, Notification, SmsMessage, Staff, Student
from app.models.base import Base
from app.notify import service
from app.notify.channels import sms_gateway
from app.security.principal import Principal
from app.security.ratelimit import RateLimiter
from app.seed.demo import DEMO_PASSWORD, seed_demo_accounts
from app.seed.generate import seed_database

T0 = datetime(2026, 12, 6, 10, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def gateway_up():
    sms_gateway.up = True
    yield
    sms_gateway.up = True


@pytest.fixture
def people(db):
    seed_database(db, today=T0.date(), scale=0.05)
    odia = db.scalars(select(Student).where(Student.preferred_language == "or").limit(1)).one()
    english = db.scalars(select(Student).where(Student.preferred_language == "en").limit(1)).one()
    return db, odia, english


def ref(s):
    return ("student", s.id)


def test_enqueue_creates_one_row_per_channel_and_dedupes(people):
    db, odia, _ = people
    args = (db, ref(odia), "request.created", {"reference": "CMP-1"})
    assert service.enqueue(*args, channels=("in_app", "sms"), dedupe="evt-1", now=T0) == 2
    assert service.enqueue(*args, channels=("in_app", "sms"), dedupe="evt-1", now=T0) == 0
    assert service.enqueue(*args, channels=("in_app",), dedupe="evt-2", now=T0) == 1
    assert len(db.scalars(select(Notification)).all()) == 3


def test_unknown_template_and_guardians_get_no_inbox(people):
    db, odia, _ = people
    with pytest.raises(KeyError):
        service.enqueue(db, ref(odia), "nope")
    g = db.scalars(select(Guardian).limit(1)).one()
    n = service.enqueue(db, ("guardian", g.id), "request.created", {"reference": "X"},
                        channels=("in_app", "sms"), now=T0)  # fmt: skip
    assert n == 1 and db.scalars(select(Notification.channel)).one() == "sms"


def test_sms_goes_out_in_the_recipients_language(people):
    db, odia, english = people
    for s in (odia, english):
        service.enqueue(db, ref(s), "request.created", {"reference": "CMP-9"},
                        channels=("sms",), now=T0)  # fmt: skip
    assert worker.process_due(db, now=T0) == {"sent": 2, "retry": 0, "dead": 0}
    bodies = {m.to_mobile: m.body for m in db.scalars(select(SmsMessage))}
    assert bodies[odia.mobile] == "ଆପଣଙ୍କ ଅନୁରୋଧ CMP-9 ଗ୍ରହଣ କରାଯାଇଛି।"
    assert bodies[english.mobile] == "Your request CMP-9 has been received."
    sent = db.scalars(select(Notification)).all()
    assert all(n.status == "sent" and n.delivered_at for n in sent)


def test_gateway_outage_retries_with_backoff_then_recovers(people):
    db, _, english = people
    service.enqueue(db, ref(english), "request.created", {"reference": "R"},
                    channels=("sms",), now=T0)  # fmt: skip
    sms_gateway.up = False
    assert worker.process_due(db, now=T0)["retry"] == 1
    n = db.scalars(select(Notification)).one()
    assert n.attempts == 1 and n.next_attempt_at > T0 + timedelta(seconds=29)
    assert "unreachable" in n.last_error
    early = worker.process_due(db, now=T0 + timedelta(seconds=5))
    assert early == {"sent": 0, "retry": 0, "dead": 0}
    sms_gateway.up = True
    assert worker.process_due(db, now=T0 + timedelta(minutes=2))["sent"] == 1
    assert db.scalars(select(SmsMessage)).one().to_mobile == english.mobile


def test_gives_up_after_the_attempt_limit_but_in_app_copy_still_arrives(people):
    db, _, english = people
    service.enqueue(db, ref(english), "request.created", {"reference": "R"},
                    channels=("in_app", "sms"), now=T0)  # fmt: skip
    sms_gateway.up = False
    now = T0
    for _ in range(worker.MAX_ATTEMPTS):
        worker.process_due(db, now=now)
        now += timedelta(hours=1)
    by_channel = {n.channel: n for n in db.scalars(select(Notification))}
    assert by_channel["sms"].status == "dead" and by_channel["sms"].attempts == worker.MAX_ATTEMPTS
    assert by_channel["in_app"].status == "sent"
    me = Principal("student", english.id, english.registration_no)
    assert len(service.inbox(db, me)) == 1  # the fallback: still visible in the app


def test_backoff_grows_and_is_bounded_jitter():
    lows = [worker.backoff(n).total_seconds() for n in (1, 2, 3, 4)]
    assert lows[0] >= 30 and all(b > a for a, b in zip(lows, lows[1:], strict=False))
    assert worker.backoff(1).total_seconds() <= 36


def test_bad_template_params_die_immediately_without_blocking_others(people):
    db, odia, english = people
    service.enqueue(db, ref(odia), "request.created", {}, channels=("sms",), now=T0)  # no params
    service.enqueue(db, ref(english), "request.created", {"reference": "OK"},
                    channels=("sms",), now=T0)  # fmt: skip
    assert worker.process_due(db, now=T0) == {"sent": 1, "retry": 0, "dead": 1}
    dead = db.scalars(select(Notification).where(Notification.status == "dead")).one()
    assert dead.attempts == 0 and "KeyError" in dead.last_error


def test_inbox_delivery_read_acted_tracking_and_ownership(people):
    db, odia, english = people
    service.enqueue(db, ref(english), "request.updated", {"reference": "R", "status": "open"},
                    now=T0)  # fmt: skip
    worker.process_due(db, now=T0)
    me = Principal("student", english.id, english.registration_no)
    other = Principal("student", odia.id, odia.registration_no)
    n = db.scalars(select(Notification)).one()
    assert n.delivered_at is None and service.unread_count(db, me) == 1
    assert service.inbox(db, other) == []
    assert not service.mark_read(db, other, n.id) and not service.mark_acted(db, other, n.id)
    assert len(service.inbox(db, me)) == 1 and n.delivered_at is not None and n.read_at is None
    assert service.mark_read(db, me, n.id) and service.unread_count(db, me) == 0
    assert n.acted_at is None
    assert service.mark_acted(db, me, n.id) and n.acted_at is not None


def test_staff_can_be_notified_too(people):
    db, *_ = people
    staff = db.scalars(select(Staff).limit(1)).one()
    service.enqueue(db, ("staff", staff.id), "request.escalated", {"reference": "R"}, now=T0)
    worker.process_due(db, now=T0)
    who = Principal("staff", staff.id, staff.staff_code)
    item = service.inbox(db, who)[0]
    assert item.template == "request.escalated" and item.params == {"reference": "R"}


def test_inbox_api_flow(people):
    db, _, english = people
    accounts = dict(seed_demo_accounts(db))
    me = db.scalars(
        select(Student).where(Student.registration_no == accounts["student (day scholar)"])
    ).one()
    service.enqueue(db, ref(me), "request.created", {"reference": "CMP-5"}, now=T0)
    worker.process_due(db, now=T0)
    db.flush()
    app.dependency_overrides[get_session] = lambda: db
    auth_api.limiter = RateLimiter(1000)
    c = TestClient(app)
    try:
        assert c.get("/api/notifications").status_code == 401
        tok = c.post(
            "/api/auth/login", json={"identifier": me.registration_no, "password": DEMO_PASSWORD}
        ).json()["token"]
        h = {"Authorization": f"Bearer {tok}"}
        box = c.get("/api/notifications", headers=h).json()
        assert (
            box["unread"] == 1
            and box["items"][0]["text"].startswith("Your request CMP-5")
            or box["items"][0]["text"].startswith("ଆପଣଙ୍କ")
        )
        nid = box["items"][0]["id"]
        assert c.post(f"/api/notifications/{nid}/read", headers=h).status_code == 200
        assert c.get("/api/notifications", headers=h).json()["unread"] == 0
        assert c.post("/api/notifications/999999/read", headers=h).status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_two_workers_never_deliver_the_same_message_twice():
    schema = f"w_{uuid.uuid4().hex[:10]}"
    with engine.connect() as c:
        c.execute(text(f'CREATE SCHEMA "{schema}"'))
        c.execute(text(f'SET search_path TO "{schema}"'))
        Base.metadata.create_all(c)
        c.commit()
    try:

        def sess():
            conn = engine.connect()
            conn.execute(text(f'SET search_path TO "{schema}"'))
            conn.commit()
            return Session(bind=conn), conn

        s, conn = sess()
        s.execute(text("INSERT INTO department (code,name) VALUES ('D','D')"))
        s.execute(text("INSERT INTO branch (code,name,department_id) VALUES ('B','B',1)"))
        s.execute(
            text(
                "INSERT INTO student (registration_no,full_name,date_of_birth,gender,mobile,"
                "college_email,first_admission_date,branch_id,residence_type,permanent_address,"
                "preferred_language,device_type,academic_status,backlog_count,created_at,updated_at)"
                " VALUES ('2301289262','T','2005-01-01','M','5000000000','t@x.example',"
                "'2023-08-01',"
                "1,'day_scholar','x','en','smartphone','active',0,now(),now())"
            )
        )
        for i in range(40):
            service.enqueue(s, ("student", 1), "request.created", {"reference": f"R{i}"},
                            channels=("sms",), dedupe=f"e{i}", now=T0)  # fmt: skip
        s.commit()
        s.close()
        conn.close()

        def work():
            ss, cc = sess()
            try:
                for _ in range(10):
                    worker.process_due(ss, now=T0, limit=5)
                    ss.commit()
            finally:
                ss.close()
                cc.close()

        threads = [threading.Thread(target=work) for _ in range(4)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        s, conn = sess()
        assert s.scalar(text("SELECT count(*) FROM sms_message")) == 40
        assert s.scalar(text("SELECT count(DISTINCT notification_id) FROM sms_message")) == 40
        s.close()
        conn.close()
    finally:
        with engine.connect() as c:
            c.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            c.commit()
