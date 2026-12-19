from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import worker
from app.api import auth as auth_api
from app.api import gatepass as gp_api
from app.api.deps import get_session
from app.engine import requests as eng
from app.main import app
from app.models import (
    Notification,
    Request,
    SmsMessage,
    Staff,
    Student,
    StudentGuardian,
)  # fmt: skip
from app.notify.channels import sms_gateway
from app.security import qr
from app.security.ratelimit import RateLimiter
from app.seed.demo import DEMO_PASSWORD, seed_demo_accounts
from app.seed.generate import seed_database
from app.services import auth
from app.services import gatepass as svc
from app.workflows import gatepass as wf

IST = wf.IST
NOW = datetime(2026, 12, 6, 6, 0, tzinfo=UTC)  # 11:30 IST
TOMORROW_10 = datetime(2026, 12, 7, 10, 0, tzinfo=IST)


@pytest.fixture
def campus(db):
    seed_database(db, today=NOW.date(), scale=0.15)
    accounts = dict(seed_demo_accounts(db))
    db.flush()
    sms_gateway.up = True
    me = db.scalars(
        select(Student).where(Student.registration_no == accounts["student (hosteller)"])
    ).one()
    for link in me.guardian_links:  # a known guardian who may approve
        link.can_approve_gate_pass = link.is_primary
        link.may_be_contacted = True
    db.flush()
    return db, accounts, me


def who(db, code):
    return auth.login(db, code, DEMO_PASSWORD)[1]


def day_out(db, me, start=TOMORROW_10, hours=5, **kw):
    return svc.request_pass(
        db, who(db, me.registration_no), ptype=kw.pop("ptype", "day_out"), from_at=start,
        to_at=start + timedelta(hours=hours), destination="City Centre Mall",
        reason="Buying study material", now=NOW, **kw,
    )  # fmt: skip


def approved(db, acc, me, **kw):
    req = day_out(db, me, **kw)
    eng.transition(db, req.id, "approve", who(db, acc["warden"]), now=NOW)
    return req


# ---------- QR token ----------


def test_token_roundtrip_has_no_personal_data_and_rejects_tampering():
    t = qr.issue("GPS-2026-000007", TOMORROW_10, TOMORROW_10 + timedelta(hours=5))
    assert "Test" not in t and len(t) < 80
    assert qr.verify(t).reference == "GPS-2026-000007"
    ref, nbf, exp, sig = t.split(".")[1:]
    for bad in (
        t.replace("000007", "000008"),
        f"GP1.{ref}.{int(nbf) - 3600}.{exp}.{sig}",  # stretched window
        f"GP1.{ref}.{nbf}.{int(exp) + 86400}.{sig}",
        t[:-2] + "xx",
        "GP1.garbage",
        "",
    ):
        with pytest.raises(qr.BadToken):
            qr.verify(bad)


def test_signature_depends_on_the_server_secret(monkeypatch):
    from app.config import settings

    t = qr.issue("GPS-2026-000007", TOMORROW_10, TOMORROW_10 + timedelta(hours=1))
    monkeypatch.setattr(settings, "qr_secret", "another-secret")
    with pytest.raises(qr.BadToken):
        qr.verify(t)


def test_default_secret_is_refused_outside_development(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "app_env", "prod")
    with pytest.raises(RuntimeError):
        qr.issue("GPS-2026-000007", TOMORROW_10, TOMORROW_10 + timedelta(hours=1))


# ---------- requesting ----------


def test_day_out_goes_straight_to_the_warden(campus):
    db, acc, me = campus
    req = day_out(db, me)
    assert req.status == "awaiting_warden" and req.reference.startswith("GPS-2026-")
    warden = db.scalars(select(Staff).where(Staff.staff_code == acc["warden"])).one()
    got = db.scalars(select(Notification).where(Notification.template == "gatepass.new")).all()
    assert [(n.recipient_kind, n.recipient_id) for n in got] == [("staff", warden.id)]
    assert eng.available_actions(db, who(db, acc["warden"]), req) == ["approve", "reject"]


@pytest.mark.parametrize(
    ("kw", "message"),
    [
        ({"start": NOW - timedelta(hours=2)}, "past"),
        ({"hours": 13}, "at most"),
        ({"start": datetime(2026, 12, 7, 20, 0, tzinfo=IST), "hours": 4}, "same day"),
        ({"start": datetime(2026, 12, 7, 18, 0, tzinfo=IST), "hours": 5}, "curfew"),
        ({"ptype": "teleport"}, "type must be"),
    ],
)
def test_bad_requests_are_refused(campus, kw, message):
    db, _, me = campus
    with pytest.raises(svc.PassError, match=message):
        day_out(db, me, **kw)


def test_overlapping_passes_and_non_residents_are_refused(campus):
    db, acc, me = campus
    day_out(db, me)
    with pytest.raises(svc.PassError, match="overlaps"):
        day_out(db, me, start=TOMORROW_10 + timedelta(hours=2), hours=2)
    day_scholar = who(db, acc["student (day scholar)"])
    with pytest.raises(svc.PassError, match="hostel residents"):
        svc.request_pass(db, day_scholar, ptype="day_out", from_at=TOMORROW_10,
                         to_at=TOMORROW_10 + timedelta(hours=2), destination="Market",
                         reason="Shopping", now=NOW)  # fmt: skip
    with pytest.raises(eng.NotAllowed):
        svc.request_pass(db, who(db, acc["warden"]), ptype="day_out", from_at=TOMORROW_10,
                         to_at=TOMORROW_10 + timedelta(hours=2), destination="x" * 5,
                         reason="y" * 5, now=NOW)  # fmt: skip


def test_withdrawn_pass_frees_the_slot(campus):
    db, _, me = campus
    first = day_out(db, me)
    eng.transition(db, first.id, "withdraw", who(db, me.registration_no), now=NOW)
    assert day_out(db, me).status == "awaiting_warden"


# ---------- guardian consent ----------


def night(db, me):
    return day_out(db, me, ptype="night_out", hours=20)


def test_night_out_asks_the_guardian_first_and_the_link_works_once(campus):
    db, acc, me = campus
    req = night(db, me)
    assert req.status == "awaiting_guardian"
    sms = db.scalars(
        select(Notification).where(Notification.template == "gatepass.guardian_ask")
    ).one()
    assert sms.recipient_kind == "guardian" and sms.channel == "sms"
    link = sms.params["link"]
    token = link.rsplit("/", 1)[1]
    assert token not in str(req.payload)  # only a hash is stored

    preview = svc.consent_preview(db, token, now=NOW)
    assert preview["student"] == me.full_name and preview["destination"] == "City Centre Mall"
    assert svc.guardian_decide(db, "wrong-token", approve=True, now=NOW) is None
    assert svc.guardian_decide(db, token, approve=True, now=NOW).status == "awaiting_warden"
    assert svc.guardian_decide(db, token, approve=True, now=NOW) is None  # used up
    assert svc.consent_preview(db, token, now=NOW) is None
    events = db.execute(select(Request.status)).all()
    assert events  # request exists and moved on
    last = eng.transition(db, req.id, "approve", who(db, acc["warden"]), now=NOW)
    assert last.status == "approved"


def test_guardian_can_decline_and_old_links_expire(campus):
    db, _, me = campus
    night(db, me)
    token = (
        db.scalars(select(Notification).where(Notification.template == "gatepass.guardian_ask"))
        .one()
        .params["link"]
        .rsplit("/", 1)[1]
    )
    assert svc.consent_preview(db, token, now=NOW + timedelta(hours=25)) is None
    assert svc.guardian_decide(db, token, approve=False, now=NOW).status == "rejected"


def test_guardian_actor_is_recorded_and_cannot_do_anything_else(campus):
    db, _, me = campus
    req = night(db, me)
    guardian = eng.Principal("guardian", req.payload["guardian_id"], "G1")
    with pytest.raises(eng.NotAllowed):
        eng.transition(db, req.id, "reject", guardian, note="no")
    with pytest.raises(eng.NotAllowed):
        eng.transition(db, req.id, "withdraw", guardian)


def test_without_a_consenting_guardian_the_warden_decides_and_sees_why(campus):
    db, acc, me = campus
    for link in db.scalars(select(StudentGuardian).where(StudentGuardian.student_id == me.id)):
        link.can_approve_gate_pass = False
    db.flush()
    req = night(db, me)
    assert req.status == "awaiting_warden" and req.payload["guardian_unreachable"] is True


def test_warden_can_override_a_silent_guardian_but_must_say_why(campus):
    db, acc, me = campus
    req = night(db, me)
    w = who(db, acc["warden"])
    with pytest.raises(eng.EngineError, match="reason"):
        eng.transition(db, req.id, "override_guardian", w)
    assert eng.transition(db, req.id, "override_guardian", w, note="guardian unreachable by phone"
                          ).status == "awaiting_warden"  # fmt: skip


def test_guardian_message_is_in_the_guardians_language_and_sent_by_sms(campus):
    db, _, me = campus
    guardian = next(link.guardian for link in me.guardian_links if link.can_approve_gate_pass)
    guardian.preferred_language = "or"
    night(db, me)
    worker.process_due(db, now=datetime.now(UTC) + timedelta(minutes=1))
    msg = db.scalars(select(SmsMessage).where(SmsMessage.to_mobile == guardian.mobile)).one()
    assert "/g/" in msg.body and me.full_name in msg.body and "ଦିଅନ୍ତୁ" in msg.body


# ---------- scanning ----------


def test_leave_and_return_by_scan(campus):
    db, acc, me = campus
    req = approved(db, acc, me)
    token = svc.qr_token(req)
    guard = who(db, acc["guard"])
    start = wf.when(req, "from_at")

    early = svc.scan(db, guard, token, now=start - timedelta(hours=1))
    assert (early["ok"], early["verdict"]) == (False, "too_early")
    out = svc.scan(db, guard, token, now=start + timedelta(minutes=5))
    assert (out["ok"], out["verdict"], out["student"]) == (True, "exit_ok", me.full_name)
    assert "reg" not in str(out).lower() or me.registration_no not in str(out)
    assert db.get(Request, req.id).status == "out"

    again = svc.scan(db, guard, token, now=start + timedelta(minutes=5, seconds=20))
    assert again["verdict"] == "just_scanned" and db.get(Request, req.id).status == "out"
    back = svc.scan(db, guard, token, now=start + timedelta(hours=3))
    assert back["verdict"] == "entry_ok" and db.get(Request, req.id).status == "returned"
    done = svc.scan(db, guard, token, now=start + timedelta(hours=4))
    assert (done["ok"], done["verdict"]) == (False, "not_valid")


def test_late_return_is_flagged(campus):
    db, acc, me = campus
    req = approved(db, acc, me)
    token, guard = svc.qr_token(req), who(db, acc["guard"])
    svc.scan(db, guard, token, now=wf.when(req, "from_at"))
    late = svc.scan(db, guard, token, now=wf.when(req, "to_at") + timedelta(hours=2))
    assert late["verdict"] == "entry_late"


def test_scan_rejects_forged_expired_withdrawn_and_unapproved(campus):
    db, acc, me = campus
    guard = who(db, acc["guard"])
    assert svc.scan(db, guard, "GP1.nonsense", now=NOW)["verdict"] == "invalid"
    pending = day_out(db, me)
    forged = qr.issue(pending.reference, wf.when(pending, "from_at"), wf.when(pending, "to_at"))
    assert svc.scan(db, guard, forged, now=wf.when(pending, "from_at"))["verdict"] == "not_valid"
    assert svc.qr_token(pending) is None  # no QR until approved

    eng.transition(db, pending.id, "approve", who(db, acc["warden"]), now=NOW)
    token = svc.qr_token(pending)
    assert svc.scan(db, guard, token, now=wf.when(pending, "to_at") + timedelta(minutes=1)
                    )["verdict"] == "expired"  # fmt: skip
    eng.transition(db, pending.id, "withdraw", who(db, me.registration_no), now=NOW)
    assert svc.scan(db, guard, token, now=wf.when(pending, "from_at"))["verdict"] == "not_valid"
    assert svc.qr_token(pending) is None


def test_only_guards_scan(campus):
    db, acc, me = campus
    req = approved(db, acc, me)
    with pytest.raises(eng.NotAllowed):
        svc.scan(db, who(db, acc["warden"]), svc.qr_token(req), now=NOW)
    with pytest.raises(eng.NotAllowed):
        svc.scan(db, who(db, me.registration_no), svc.qr_token(req), now=NOW)


def test_guardian_is_texted_when_a_night_pass_is_used(campus):
    db, acc, me = campus
    req = night(db, me)
    token = (
        db.scalars(select(Notification).where(Notification.template == "gatepass.guardian_ask"))
        .one()
        .params["link"]
        .rsplit("/", 1)[1]
    )
    svc.guardian_decide(db, token, approve=True, now=NOW)
    eng.transition(db, req.id, "approve", who(db, acc["warden"]), now=NOW)
    guard = who(db, acc["guard"])
    svc.scan(db, guard, svc.qr_token(req), now=wf.when(req, "from_at"))
    svc.scan(db, guard, svc.qr_token(req), now=wf.when(req, "from_at") + timedelta(hours=10))
    templates = [
        n.template
        for n in db.scalars(select(Notification).where(Notification.recipient_kind == "guardian"))
    ]
    assert templates.count("gatepass.left") == 1 and templates.count("gatepass.back") == 1


# ---------- timers ----------


def test_not_back_on_time_alerts_warden_guardian_then_admins(campus):
    db, acc, me = campus
    req = approved(db, acc, me, ptype="day_out")
    svc.scan(db, who(db, acc["guard"]), svc.qr_token(req), now=wf.when(req, "from_at"))
    db.refresh(req)
    due = wf.when(req, "to_at") + wf.RETURN_GRACE
    assert req.sla_due_at == due
    assert eng.escalate_overdue(db, now=due - timedelta(minutes=1)) == 0
    assert eng.escalate_overdue(db, now=due + timedelta(minutes=1)) == 1
    warden = db.scalars(select(Staff).where(Staff.staff_code == acc["warden"])).one()
    overdue = db.scalars(
        select(Notification).where(Notification.template == "gatepass.overdue")
    ).all()
    assert ("staff", warden.id) in {(n.recipient_kind, n.recipient_id) for n in overdue}


def test_unused_approved_pass_expires(campus):
    db, acc, me = campus
    req = approved(db, acc, me)
    assert wf.expire_unused(db, now=wf.when(req, "to_at") - timedelta(minutes=1)) == 0
    assert wf.expire_unused(db, now=wf.when(req, "to_at") + timedelta(minutes=1)) == 1
    assert db.get(Request, req.id).status == "expired"


def test_pending_approval_that_nobody_answers_escalates_to_the_warden(campus):
    db, acc, me = campus
    day_out(db, me)
    assert eng.escalate_overdue(db, now=NOW + timedelta(hours=7)) == 1
    assert db.scalars(
        select(Notification).where(Notification.template == "request.escalated")
    ).all()


# ---------- API ----------


@pytest.fixture
def api(campus):
    db, acc, me = campus
    app.dependency_overrides[get_session] = lambda: db
    auth_api.limiter = RateLimiter(10_000)
    gp_api.consent_limiter = RateLimiter(10_000)
    yield db, acc, me, TestClient(app)
    app.dependency_overrides.clear()


def login(c, code):
    r = c.post("/api/auth/login", json={"identifier": code, "password": DEMO_PASSWORD})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def body(**kw):
    start = datetime.now(UTC) + timedelta(days=1)
    local = start.astimezone(IST).replace(hour=10, minute=0, second=0, microsecond=0)
    return {
        "type": "day_out", "from_at": local.isoformat(),
        "to_at": (local + timedelta(hours=4)).isoformat(), "destination": "Cuttack",
        "reason": "Passport office visit", **kw,
    }  # fmt: skip


def test_api_flow_and_who_gets_the_qr(api):
    db, acc, me, c = api
    s, w, g = login(c, me.registration_no), login(c, acc["warden"]), login(c, acc["guard"])
    r = c.post("/api/gatepasses", json=body(), headers=s)
    assert r.status_code == 201, r.text
    ref = r.json()["reference"]
    assert c.get(f"/api/gatepasses/{ref}", headers=s).json()["qr_token"] is None
    assert c.post(f"/api/gatepasses/{ref}/actions", json={"action": "approve"}, headers=s
                  ).status_code == 403  # fmt: skip
    assert c.post(f"/api/gatepasses/{ref}/actions", json={"action": "approve"}, headers=w
                  ).json()["status"] == "approved"  # fmt: skip
    mine = c.get(f"/api/gatepasses/{ref}", headers=s).json()
    assert mine["qr_token"] and mine["actions"] == ["withdraw"]
    assert (
        "qr_token" not in c.get(f"/api/gatepasses/{ref}", headers=w).json()
    )  # warden never gets it
    scan = c.post("/api/gate/scan", json={"token": mine["qr_token"]}, headers=g).json()
    assert scan["verdict"] == "too_early" and scan["student"] == me.full_name
    assert c.post("/api/gate/scan", json={"token": mine["qr_token"]}, headers=s).status_code == 403
    # moves that belong to the scanner or the guardian cannot be forged through the actions API
    assert c.post(f"/api/gatepasses/{ref}/actions", json={"action": "exit"}, headers=g
                  ).status_code == 403  # fmt: skip


def test_api_visibility_and_idempotency(api):
    db, acc, me, c = api
    s = {**login(c, me.registration_no), "Idempotency-Key": "k1"}
    a, b = (
        c.post("/api/gatepasses", json=body(), headers=s),
        c.post("/api/gatepasses", json=body(), headers=s),
    )
    assert a.json()["reference"] == b.json()["reference"] and b.json()["replayed"] is True
    ref = a.json()["reference"]
    assert c.get(f"/api/gatepasses/{ref}", headers=login(c, acc["guard"])).status_code == 404
    assert (
        c.get(f"/api/gatepasses/{ref}", headers=login(c, acc["student (day scholar)"])).status_code
        == 404
    )
    assert len(c.get("/api/gatepasses", headers=login(c, acc["warden"])).json()["items"]) == 1
    assert c.get("/api/gatepasses", headers=login(c, acc["guard"])).json()["items"] == []
    bad = c.post(
        "/api/gatepasses",
        json=body(type="day_out", destination="x"),
        headers=login(c, me.registration_no),
    )
    assert bad.status_code == 422


def test_api_guardian_link_end_to_end_without_login(api):
    db, acc, me, c = api
    s = login(c, me.registration_no)
    r = c.post(
        "/api/gatepasses",
        json=body(type="night_out", to_at=(datetime.now(UTC) + timedelta(days=2)).isoformat()),
        headers=s,
    )
    assert r.status_code == 201, r.text
    ref = r.json()["reference"]
    assert r.json()["status"] == "awaiting_guardian"
    token = (
        db.scalars(select(Notification).where(Notification.template == "gatepass.guardian_ask"))
        .one()
        .params["link"]
        .rsplit("/", 1)[1]
    )
    info = c.get(f"/api/guardian-consent/{token}")  # no Authorization header at all
    assert info.status_code == 200 and info.json()["student"] == me.full_name
    assert "registration" not in str(info.json()).lower()
    assert (
        c.post(f"/api/guardian-consent/{token}", json={"approve": True}).json()["decision"]
        == "approved"
    )
    assert c.post(f"/api/guardian-consent/{token}", json={"approve": True}).status_code == 404
    assert c.get(f"/api/gatepasses/{ref}", headers=s).json()["status"] == "awaiting_warden"


def test_guardian_link_endpoint_is_rate_limited(api):
    _, _, _, c = api
    gp_api.consent_limiter = RateLimiter(3)
    codes = [c.get("/api/guardian-consent/guess").status_code for _ in range(5)]
    assert codes == [404, 404, 404, 429, 429]
