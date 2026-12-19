"""SOS, roll call, visitors, consent, data export, access log, retention, office-day deadlines."""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select

from app.engine import calendar
from app.models import Holiday, Notification, SmsMessage, Student
from app.services import privacy
from tests import test_fees as tf
from tests.test_fees import sign_in

campus = tf.campus


def test_sos_pages_responders_once_and_is_acknowledged_then_resolved(campus):
    db, acc, c = campus
    stu = sign_in(c, acc["student (hosteller)"])
    r = c.post(
        "/api/sos", json={"kind": "medical", "note": "chest pain", "place": "Room 204"}, headers=stu
    )
    assert r.status_code == 201, r.text
    again = c.post("/api/sos", json={"kind": "medical"}, headers=stu)
    assert again.json()["id"] == r.json()["id"]  # a second press does not page everyone again
    sent = db.scalar(select(Notification).where(Notification.template == "sos.alert"))
    assert sent is not None

    guard = sign_in(c, acc["guard"])
    items = c.get("/api/sos", headers=guard).json()["items"]
    assert items[0]["status"] == "open" and items[0]["registration_no"]
    aid = items[0]["id"]
    assert (
        c.post(f"/api/sos/{aid}/actions", json={"action": "acknowledge"}, headers=stu).status_code
        == 403
    )
    assert (
        c.post(f"/api/sos/{aid}/actions", json={"action": "acknowledge"}, headers=guard).json()[
            "status"
        ]
        == "acknowledged"
    )
    assert (
        c.post(f"/api/sos/{aid}/actions", json={"action": "resolve"}, headers=guard).status_code
        == 422
    )
    done = c.post(
        f"/api/sos/{aid}/actions",
        json={"action": "resolve", "note": "taken to the clinic"},
        headers=guard,
    )
    assert done.json()["status"] == "resolved"
    assert c.get("/api/sos", headers=stu).json()["items"][0]["status"] == "resolved"
    assert "mobile" not in c.get("/api/sos", headers=stu).json()["items"][0]


def test_roll_call_flags_only_absentees_without_a_pass(campus):
    db, acc, c = campus
    warden = sign_in(c, acc["warden"])
    hostels = c.get("/api/rollcall", headers=warden).json()["hostels"]
    assert hostels
    sheet = c.get(f"/api/rollcall/{hostels[0]}", headers=warden).json()
    assert sheet["students"]
    reg = sheet["students"][0]["registration_no"]
    r = c.post("/api/rollcall", json={"hostel_id": hostels[0], "absent": [reg]}, headers=warden)
    assert r.status_code == 200 and [u["registration_no"] for u in r.json()["unexplained"]] == [reg]
    assert (
        c.post(
            "/api/rollcall",
            json={"hostel_id": hostels[0], "absent": ["0000000000"]},
            headers=warden,
        ).status_code
        == 422
    )
    # someone else's hostel is off limits
    stu = sign_in(c, acc["student (hosteller)"])
    assert c.get(f"/api/rollcall/{hostels[0]}", headers=stu).status_code == 403


def test_visitors_preregister_and_walk_in_tell_the_student(campus):
    db, acc, c = campus
    stu = sign_in(c, acc["student (hosteller)"])
    guard = sign_in(c, acc["guard"])
    v = c.post(
        "/api/visitors", json={"name": "Meera Das", "relation": "mother"}, headers=stu
    ).json()
    assert (
        c.post(
            "/api/visitors/gate", json={"action": "out", "visitor_id": v["id"]}, headers=guard
        ).status_code
        == 422
    )
    assert c.post(
        "/api/visitors/gate", json={"action": "in", "visitor_id": v["id"]}, headers=guard
    ).json()["in_at"]
    assert c.post(
        "/api/visitors/gate", json={"action": "out", "visitor_id": v["id"]}, headers=guard
    ).json()["out_at"]
    w = c.post(
        "/api/visitors/gate",
        json={
            "action": "walkin",
            "host_registration_no": acc["student (hosteller)"],
            "name": "Courier",
            "id_last4": "4821",
        },
        headers=guard,
    )
    assert w.status_code == 200 and not w.json()["expected"]
    bad = c.post(
        "/api/visitors/gate",
        json={
            "action": "walkin",
            "host_registration_no": acc["student (hosteller)"],
            "name": "X Y",
            "id_last4": "123456789012",
        },
        headers=guard,
    )
    assert bad.status_code == 422
    assert (
        c.post(
            "/api/visitors/gate", json={"action": "in", "visitor_id": v["id"]}, headers=stu
        ).status_code
        == 403
    )
    assert len(c.get("/api/visitors", headers=stu).json()["items"]) == 2


def test_consent_opt_out_stops_sms_but_not_the_app_inbox_and_export_lists_viewers(campus):
    db, acc, c = campus
    reg = acc["student (hosteller)"]
    stu = sign_in(c, reg)
    me = db.scalar(select(Student).where(Student.registration_no == reg))
    me.device_type = "feature_phone"
    db.flush()
    assert (
        c.post(
            "/api/privacy/consent",
            json={"purpose": "forum_identity", "granted": False},
            headers=stu,
        ).status_code
        == 422
    )
    c.post("/api/privacy/consent", json={"purpose": "sms_updates", "granted": False}, headers=stu)
    assert privacy.may_sms(db, me.id) is False
    ref = c.post(
        "/api/certificates", json={"type": "bonafide", "purpose": "bank account"}, headers=stu
    ).json()["reference"]
    chans = {
        n.channel
        for n in db.scalars(
            select(Notification).where(
                Notification.recipient_id == me.id, Notification.recipient_kind == "student"
            )
        )
    }
    assert chans == {"in_app"}, (ref, chans)

    # a clerk opens the student's fee record: the student can see that, and so can the export
    acct = sign_in(c, acc["accounts"])
    assert c.get(f"/api/counter/student/{reg}", headers=acct).status_code == 200
    seen = c.get("/api/privacy", headers=stu).json()["viewed"]
    assert seen and seen[0]["what"] == "fees and receipts"
    exp = c.get("/api/privacy/export", headers=stu).json()
    assert exp["profile"]["registration_no"] == reg and exp["who_viewed_my_record"]
    req = c.post("/api/privacy/request", json={"what": "erased"}, headers=stu)
    assert req.status_code == 201 and req.json()["reference"].startswith("DPR-")
    # admins can audit access; students cannot
    assert c.get("/api/access-log", headers=stu).status_code == 403
    assert c.get(
        "/api/access-log", params={"registration_no": reg}, headers=sign_in(c, acc["admin"])
    ).json()["items"]


def test_retention_deletes_old_sms_and_keeps_recent(campus):
    db, acc, c = campus
    old = datetime.now(UTC) - timedelta(days=200)
    db.add(SmsMessage(to_mobile="9000000001", body="old", at=old))
    db.add(SmsMessage(to_mobile="9000000002", body="new", at=datetime.now(UTC)))
    db.flush()
    n = privacy.purge(db)
    assert n["sms"] >= 1
    left = {
        m.body
        for m in db.scalars(
            select(SmsMessage).where(SmsMessage.to_mobile.in_(["9000000001", "9000000002"]))
        )
    }
    assert left == {"new"}


def test_deadlines_skip_sundays_and_holidays(campus):
    db, acc, c = campus
    friday = datetime(2026, 12, 4, 10, 0, tzinfo=calendar.IST)  # a Friday
    assert friday.weekday() == 4
    due = calendar.add_office_hours(db, friday, 48)  # Sunday in between pushes it a day
    assert due.astimezone(calendar.IST).date() == date(2026, 12, 7)  # Monday
    db.add(Holiday(day=date(2026, 12, 7), name="Test holiday"))
    db.flush()
    due = calendar.add_office_hours(db, friday, 48)
    assert due.astimezone(calendar.IST).date() == date(2026, 12, 8)
