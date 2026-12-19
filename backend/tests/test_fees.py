import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api import auth as auth_api
from app.api import certificates as cert_api
from app.api import fees as fees_api
from app.api.deps import get_session
from app.config import settings
from app.main import app
from app.models import Payment, Student, StudentDue
from app.security.ratelimit import RateLimiter
from app.seed.demo import DEMO_PASSWORD, seed_demo_accounts
from app.seed.generate import seed_database


@pytest.fixture
def campus(db):
    seed_database(db, today=datetime.now(UTC).date(), scale=0.15)
    acc = dict(seed_demo_accounts(db))
    db.flush()
    app.dependency_overrides[get_session] = lambda: db
    auth_api.limiter = RateLimiter(10_000)
    cert_api.verify_limiter = RateLimiter(10_000)
    fees_api.webhook_limiter = RateLimiter(10_000)
    yield db, acc, TestClient(app)
    app.dependency_overrides.clear()


def sign_in(c, login):
    r = c.post("/api/auth/login", json={"identifier": login, "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def owing(db, acc, amount=1000):
    """The demo hosteller, with one fee of known size and nothing paid yet."""
    me = db.scalar(select(Student).where(Student.registration_no == acc["student (hosteller)"]))
    due = db.scalars(select(StudentDue).where(StudentDue.student_id == me.id)).first()
    due.amount_due, due.amount_paid = amount, 0
    due.due_date = datetime.now(UTC).date() + timedelta(days=10)
    db.flush()
    return me, due


def pay(c, h, me, due, amount, mode="cash", **kw):
    body = {"registration_no": me.registration_no, "due_id": due.id, "amount": amount,
            "mode": mode, **kw}  # fmt: skip
    return c.post("/api/counter/payments", json=body, headers=h)


def test_counter_payment_updates_the_due_and_gives_a_verifiable_receipt(campus):
    db, acc, c = campus
    me, due = owing(db, acc)
    acct = sign_in(c, acc["accounts"])
    r = pay(c, acct, me, due, 400, paid_by="Father")
    assert r.status_code == 201, r.text
    rec = r.json()
    assert (
        rec["receipt_no"].startswith("RCP-") and rec["amount"] == 400 and rec["paid_by"] == "Father"
    )
    db.refresh(due)
    assert due.amount_paid == 400

    # the student sees it, downloads it, and anyone can verify the printed code
    s = sign_in(c, me.registration_no)
    mine = c.get("/api/fees", headers=s).json()
    assert mine["receipts"][0]["receipt_no"] == rec["receipt_no"]
    pdf = c.get(f"/api/receipts/{rec['receipt_no']}/pdf", headers=s)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    ok = c.get(f"/api/verify/{rec['verify_code']}").json()
    assert ok["valid"] is True and ok["amount"] == 400 and "name" not in ok
    assert c.get("/api/verify/RC1.RCP-2026-000001.1.bad").json()["valid"] is False
    other = sign_in(c, acc["student (day scholar)"])
    assert c.get(f"/api/receipts/{rec['receipt_no']}/pdf", headers=other).status_code == 404


def test_cannot_overpay_or_enter_the_same_transaction_twice(campus):
    db, acc, c = campus
    me, due = owing(db, acc)
    acct = sign_in(c, acc["accounts"])
    assert pay(c, acct, me, due, 1001).status_code == 422  # more than is due
    assert pay(c, acct, me, due, 100, mode="dd").status_code == 422  # a DD needs its number
    assert pay(c, acct, me, due, 100, mode="dd", txn_ref="DD123").status_code == 201
    assert pay(c, acct, me, due, 100, mode="dd", txn_ref="DD123").status_code == 422
    assert (
        pay(c, acct, me, due, 100, mode="online", txn_ref="X1").status_code == 422
    )  # not by staff
    s = sign_in(c, me.registration_no)
    assert pay(c, s, me, due, 10).status_code == 403  # a student cannot take money


def test_a_retried_tap_with_the_same_key_gives_one_receipt(campus):
    db, acc, c = campus
    me, due = owing(db, acc)
    acct = {**sign_in(c, acc["accounts"]), "Idempotency-Key": "k-1"}
    body = {"registration_no": me.registration_no, "due_id": due.id, "amount": 300, "mode": "cash"}
    first = c.post("/api/counter/payments", json=body, headers=acct).json()
    again = c.post("/api/counter/payments", json=body, headers=acct).json()
    assert first["receipt_no"] == again["receipt_no"] and again["replayed"] is True
    assert len(db.scalars(select(Payment)).all()) == 1
    db.refresh(due)
    assert due.amount_paid == 300


def test_reversal_needs_someone_else_and_a_reason(campus):
    db, acc, c = campus
    me, due = owing(db, acc)
    acct = sign_in(c, acc["accounts"])
    rec = pay(c, acct, me, due, 500).json()
    url = f"/api/counter/payments/{rec['receipt_no']}/reverse"
    assert c.post(url, json={"note": "wrong student"}, headers=acct).status_code == 403
    admin = sign_in(c, acc["admin"])
    assert c.post(url, json={"note": " "}, headers=admin).status_code == 422
    assert c.post(url, json={"note": "wrong student"}, headers=admin).status_code == 200
    db.refresh(due)
    assert due.amount_paid == 0
    assert c.post(url, json={"note": "again"}, headers=admin).status_code == 422
    assert c.get(f"/api/verify/{rec['verify_code']}").json()["valid"] is False


def test_online_payment_credits_once_even_if_the_webhook_repeats(campus):
    db, acc, c = campus
    me, due = owing(db, acc)
    s = sign_in(c, me.registration_no)
    intent = c.post("/api/fees/pay", json={"due_id": due.id, "amount": 700}, headers=s).json()
    assert (
        c.post("/api/fees/pay", json={"due_id": due.id, "amount": 5000}, headers=s).status_code
        == 422
    )
    body = {"intent_id": intent["intent_id"], "gateway_ref": "BANK-777", "status": "paid"}
    r1 = c.post("/api/payments/webhook", json=body).json()
    r2 = c.post("/api/payments/webhook", json=body).json()
    assert r1["receipt_no"] == r2["receipt_no"]
    db.refresh(due)
    assert due.amount_paid == 700
    st = c.get(f"/api/fees/intents/{intent['intent_id']}", headers=s).json()
    assert st["status"] == "paid" and st["receipt_no"] == r1["receipt_no"]


def test_webhook_needs_the_signature_when_a_secret_is_set(campus, monkeypatch):
    db, acc, c = campus
    me, due = owing(db, acc)
    s = sign_in(c, me.registration_no)
    intent = c.post("/api/fees/pay", json={"due_id": due.id, "amount": 100}, headers=s).json()
    monkeypatch.setattr(settings, "payment_webhook_secret", "pay-secret")
    raw = json.dumps({"intent_id": intent["intent_id"], "gateway_ref": "B-1", "status": "paid"})
    assert c.post("/api/payments/webhook", content=raw).status_code == 404
    bad = {"X-Gateway-Signature": "00"}
    assert c.post("/api/payments/webhook", content=raw, headers=bad).status_code == 404
    sig = hmac.new(b"pay-secret", raw.encode(), hashlib.sha256).hexdigest()
    good = {"X-Gateway-Signature": sig}
    assert c.post("/api/payments/webhook", content=raw, headers=good).status_code == 200
    # outside development, with no secret configured, the endpoint does not exist
    monkeypatch.setattr(settings, "payment_webhook_secret", "")
    monkeypatch.setattr(settings, "app_env", "production")
    assert c.post("/api/payments/webhook", content=raw).status_code == 404
    assert c.post("/api/dev/pay/x", json={"outcome": "paid"}).status_code == 404


def test_queue_gives_one_place_in_line_and_warns_the_one_behind(campus):
    db, acc, c = campus
    from app.models import Notification

    students = db.scalars(select(Student).where(Student.academic_status == "active").limit(5)).all()
    from app.services.auth import create_credential

    heads = []
    for st in students:
        create_credential(db, student=st, password=DEMO_PASSWORD, must_change=False)
        heads.append(sign_in(c, st.registration_no))
    db.flush()
    nums = []
    for h in heads:
        t = c.post("/api/queue/tokens", json={"purpose": "fees"}, headers=h).json()
        again = c.post("/api/queue/tokens", json={"purpose": "fees"}, headers=h).json()
        assert t["number"] == again["number"]
        nums.append(t["number"])
    assert nums == [1, 2, 3, 4, 5]
    assert c.get("/api/queue/mine", headers=heads[4]).json()["items"][0]["ahead"] == 4

    clerk = sign_in(c, acc["accounts"])
    assert c.post("/api/queue/next", json={"purpose": "fees"}, headers=heads[0]).status_code == 403
    called = c.post("/api/queue/next", json={"purpose": "fees"}, headers=clerk).json()["called"]
    assert called["number"] == 1
    board = c.get("/api/queue/board?purpose=fees", headers=clerk).json()
    assert board["now_serving"][0]["number"] == 1 and board["waiting_count"] == 4
    templates = {n.template for n in db.scalars(select(Notification))}
    assert {"queue.called", "queue.soon"} <= templates
    nxt = c.post("/api/queue/next", json={"purpose": "fees"}, headers=clerk).json()["called"]
    assert nxt["number"] == 2
    mine = c.get("/api/queue/mine", headers=heads[0]).json()["items"][0]
    assert mine["status"] == "served"
    assert c.post(f"/api/queue/tokens/{nxt['id']}/finish", json={"outcome": "no_show"},
                  headers=clerk).json()["status"] == "no_show"  # fmt: skip


def test_scholarship_tracking_tells_the_student_what_is_missing(campus):
    db, acc, c = campus
    me, _ = owing(db, acc)
    acct = sign_in(c, acc["accounts"])
    r = c.post("/api/counter/scholarships", headers=acct, json={
        "registration_no": me.registration_no, "scheme": "Post-matric", "year": "2026-27",
        "expected": 20000})  # fmt: skip
    assert r.status_code == 201
    sid = r.json()["id"]
    url = f"/api/scholarships/{sid}/status"
    assert c.post(url, json={"status": "documents_pending"}, headers=acct).status_code == 422
    ok = c.post(url, json={"status": "documents_pending", "note": "Income certificate"},
                headers=acct)  # fmt: skip
    assert ok.status_code == 200
    assert c.post(url, json={"status": "credited"}, headers=acct).status_code == 422
    assert (
        c.post(url, json={"status": "credited", "credited": 18000}, headers=acct).status_code == 200
    )
    s = sign_in(c, me.registration_no)
    sch = c.get("/api/fees", headers=s).json()["scholarships"][0]
    assert sch["status"] == "credited" and sch["credited"] == 18000 and len(sch["history"]) == 3
    assert c.post(url, json={"status": "verified"}, headers=s).status_code == 403


def test_concession_is_decided_by_the_principal_office_not_accounts(campus):
    db, acc, c = campus
    me, due = owing(db, acc)
    s, acct = sign_in(c, me.registration_no), sign_in(c, acc["accounts"])
    r = c.post("/api/finance", headers=s, json={"type": "concession", "amount": 300,
               "due_id": due.id, "reason": "Family income fell this year"})  # fmt: skip
    assert r.status_code == 201, r.text
    ref = r.json()["reference"]
    dup = c.post("/api/finance", headers=s, json={"type": "concession", "amount": 300,
                 "due_id": due.id, "reason": "Family income fell this year"})  # fmt: skip
    assert dup.status_code == 422

    def act(h, a, note=None):
        return c.post(f"/api/finance/{ref}/actions", json={"action": a, "note": note}, headers=h)

    assert act(acct, "take").status_code == 200
    assert act(acct, "approve").status_code == 403  # accounts cannot approve a concession
    admin = sign_in(c, acc["admin"])
    assert act(admin, "approve").json()["status"] == "approved"
    assert act(acct, "settle").json()["status"] == "settled"
    db.refresh(due)
    assert due.amount_due == 700  # the concession was applied
    other = sign_in(c, acc["student (day scholar)"])
    assert c.get(f"/api/finance/{ref}", headers=other).status_code == 404


def test_payment_dispute_can_be_resolved_directly_and_refund_is_checked(campus):
    db, acc, c = campus
    me, due = owing(db, acc)
    s, acct = sign_in(c, me.registration_no), sign_in(c, acc["accounts"])
    assert c.post("/api/finance", headers=s, json={"type": "refund_mess", "reason": "Left hostel"}
                  ).status_code == 422  # a refund of mess advance needs an amount  # fmt: skip
    ref = c.post("/api/finance", headers=s, json={"type": "payment_dispute", "txn_ref": "UPI9",
                 "reason": "Paid but it still shows due"}).json()["reference"]  # fmt: skip
    c.post(f"/api/finance/{ref}/actions", json={"action": "take"}, headers=acct)
    r = c.post(f"/api/finance/{ref}/actions", json={"action": "resolve"}, headers=acct)
    assert r.status_code == 422 or r.status_code == 409  # a note is required
    r = c.post(f"/api/finance/{ref}/actions", json={"action": "resolve",
               "note": "Found in the bank statement, receipt issued"}, headers=acct)  # fmt: skip
    assert r.json()["status"] == "settled"


def test_daybook_totals_by_mode(campus):
    db, acc, c = campus
    me, due = owing(db, acc)
    acct = sign_in(c, acc["accounts"])
    pay(c, acct, me, due, 200)
    pay(c, acct, me, due, 300, mode="upi", txn_ref="U1")
    book = c.get("/api/counter/daybook", headers=acct).json()
    assert book["total"] == 500 and book["by_mode"] == {"cash": 200, "upi": 300}
    assert len(book["receipts"]) == 2
    s = sign_in(c, me.registration_no)
    assert c.get("/api/counter/daybook", headers=s).status_code == 403
