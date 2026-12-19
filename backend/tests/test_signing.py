"""The Principal signs letters on letterhead; a clerk checks, nobody signs in their place."""

from datetime import date, timedelta

from sqlalchemy import select

from app.models import Request
from tests import test_fees as tf
from tests.test_fees import owing, sign_in

campus = tf.campus  # the same seeded campus fixture


def ask(c, h, ctype="bonafide_signed", purpose="passport application"):
    r = c.post("/api/certificates", json={"type": ctype, "purpose": purpose}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["reference"]


def act(c, h, ref, action, note=None):
    return c.post(
        f"/api/certificates/{ref}/actions", json={"action": action, "note": note}, headers=h
    )


def test_principal_letter_flow_and_letterhead_pdf(campus):
    db, acc, c = campus
    stu = sign_in(c, acc["student (hosteller)"])
    ref = ask(c, stu)
    clerk = sign_in(c, acc["clerk"])
    assert act(c, clerk, ref, "take").status_code == 200
    # the clerk cannot sign a principal's letter, and neither can an admin
    assert act(c, clerk, ref, "send_for_signature").json()["status"] == "awaiting_signature"
    assert act(c, clerk, ref, "issue").status_code == 403
    assert act(c, sign_in(c, acc["admin"]), ref, "issue").status_code in (403, 409)

    prn = sign_in(c, acc["principal"])
    queue = c.get("/api/certificates/to-sign", headers=prn).json()["items"]
    assert [i["reference"] for i in queue] == [ref]
    out = c.post("/api/certificates/sign-batch", json={"references": [ref]}, headers=prn).json()
    assert out["signed"] == [ref] and not out["failed"]

    pdf = c.get(f"/api/certificates/{ref}/pdf", headers=stu)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    doc = c.get(f"/api/certificates/{ref}/document", headers=stu).json()
    assert doc["letterhead"] and doc["signed_by"] and doc["valid_until"]
    code = doc["verify_code"]
    v = c.get(f"/api/verify/{code}").json()
    assert v["valid"] and v["signed_by"] == doc["signed_by"]


def test_letter_lapses_after_its_validity(campus):
    db, acc, c = campus
    stu = sign_in(c, acc["student (hosteller)"])
    ref = ask(c, stu, "study_letter", "visa")
    clerk = sign_in(c, acc["clerk"])
    act(c, clerk, ref, "take")
    act(c, clerk, ref, "send_for_signature")
    c.post(
        "/api/certificates/sign-batch",
        json={"references": [ref]},
        headers=sign_in(c, acc["principal"]),
    )
    req = db.scalar(select(Request).where(Request.reference == ref))
    code = req.payload["verify_code"]
    assert c.get(f"/api/verify/{code}").json()["valid"] is True
    req.payload = {**req.payload, "valid_until": (date.today() - timedelta(days=1)).isoformat()}
    db.flush()
    v = c.get(f"/api/verify/{code}").json()
    assert v["valid"] is False and "lapsed" in v["reason"]


def test_transfer_certificate_blocked_while_dues_remain_and_batch_reports_it(campus):
    db, acc, c = campus
    stu = sign_in(c, acc["student (hosteller)"])
    owing(db, acc, 500)
    ref = ask(c, stu, "transfer", "joining another college")
    clerk = sign_in(c, acc["clerk"])
    act(c, clerk, ref, "take")
    act(c, clerk, ref, "send_for_signature")
    prn = sign_in(c, acc["principal"])
    assert c.get("/api/certificates/to-sign", headers=prn).json()["items"] == []  # not signable yet
    out = c.post("/api/certificates/sign-batch", json={"references": [ref]}, headers=prn).json()
    assert out["signed"] == [] and out["failed"]
