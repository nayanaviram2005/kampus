# ruff: noqa: E501, F811, F401
"""Sections: charges paid at Accounts, Examination backs and rechecks, the service desk, rates."""

from datetime import date, timedelta

from sqlalchemy import select

from app.models import (
    BacklogSubject,
    Component,
    Mark,
    Notification,
    Scholarship,
    Student,
    Teaching,
)
from tests.test_academics import campus, school  # noqa: F401, F811
from tests.test_fees import sign_in


def _results(db, me, marks_by_index):
    """Publish a semester paper for the student's classes: index -> marks out of 100."""
    ts = db.scalars(select(Teaching).where(Teaching.section_id == me.section_id).order_by(Teaching.id)).all()
    for i, got in marks_by_index.items():
        comp = Component(teaching_id=ts[i].id, name="End-sem test", kind="semester", max_marks=100, status="published")
        db.add(comp)
        db.flush()
        db.add(Mark(component_id=comp.id, student_id=me.id, marks=got))
    db.flush()
    return ts


def _window(c, cell, kind, days=10):
    r = c.post(
        "/api/exam-cell/windows",
        json={
            "kind": kind, "title": f"{kind} window", "academic_year": "2026-27",
            "opens_on": (date.today() - timedelta(days=1)).isoformat(),
            "closes_on": (date.today() + timedelta(days=days)).isoformat(),
            "exam_starts_on": (date.today() + timedelta(days=30)).isoformat(),
        },
        headers=cell,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _pay_online(c, stu, charge_id):
    r = c.post(f"/api/charges/{charge_id}/pay", headers=stu)
    assert r.status_code == 201, r.text
    iid = r.json()["intent_id"]
    done = c.post(f"/api/dev/pay/{iid}", json={"outcome": "paid"})
    assert done.status_code == 200, done.text
    return done.json()["receipt_no"]


def test_back_paper_registration_is_paid_at_accounts_then_confirmed(school):
    db, acc, c = school
    me = db.scalar(select(Student).where(Student.registration_no == acc["student (hosteller)"]))
    _results(db, me, {0: 12, 1: 15})
    stu, cell = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["exam cell"])
    day = sign_in(c, acc["student (day scholar)"])
    wid = _window(c, cell, "back")

    sec = c.get("/api/exam-section", headers=stu).json()
    codes = [b["code"] for b in sec["backlogs"]]
    assert len(codes) == 2 and sec["rates"]["back_exam"] == 200
    assert c.get("/api/exam-cell/windows", headers=stu).status_code == 403

    # a subject that is not yours, and an empty choice, are refused
    assert c.post("/api/exam-section/backs", json={"window_id": wid, "codes": ["ZZ999"]}, headers=stu).status_code == 422
    assert c.post("/api/exam-section/backs", json={"window_id": wid, "codes": []}, headers=stu).status_code == 422

    reg = c.post("/api/exam-section/backs", json={"window_id": wid, "codes": codes}, headers=stu)
    assert reg.status_code == 201, reg.text
    body = reg.json()
    assert body["total"] == 400 and body["status"] == "awaiting_payment"
    assert [i["fee"] for i in body["items"]] == [200, 200]
    cid = body["charge_id"]
    assert c.get("/api/charges", headers=day).json()["items"] == []  # someone else's charge is not visible
    assert c.get(f"/api/charges/{cid}", headers=day).status_code == 422

    receipt = _pay_online(c, stu, cid)
    sec = c.get("/api/exam-section", headers=stu).json()
    assert sec["registrations"][0]["status"] == "confirmed"
    assert any(r["receipt_no"] == receipt for r in c.get("/api/fees", headers=stu).json()["receipts"])
    assert db.scalar(select(Notification).where(Notification.template == "exam.back_confirmed"))
    again = c.post("/api/exam-section/backs", json={"window_id": wid, "codes": codes[:1]}, headers=stu)
    assert again.status_code == 422

    summary = c.get(f"/api/exam-cell/backs/{wid}", headers=cell).json()
    assert {s["code"]: s["confirmed"] for s in summary["subjects"]} == {codes[0]: 1, codes[1]: 1}
    assert "registration_no" in c.get(f"/api/exam-cell/backs/{wid}/csv", headers=cell).text
    rid = summary["subjects"][0]["students"][0]["reg_id"]
    r = c.post(f"/api/exam-cell/backs/registrations/{rid}/result", json={"code": codes[0], "passed": True}, headers=cell)
    assert r.status_code == 200, r.text
    assert [b["code"] for b in c.get("/api/exam-section", headers=stu).json()["backlogs"]] == [codes[1]]
    assert db.scalar(select(BacklogSubject).where(BacklogSubject.subject_code == codes[0])).status == "cleared"


def test_reversing_a_charge_payment_puts_the_registration_back_to_unpaid(school):
    db, acc, c = school
    me = db.scalar(select(Student).where(Student.registration_no == acc["student (hosteller)"]))
    _results(db, me, {0: 5})
    stu, cell, admin = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["exam cell"]), sign_in(c, acc["admin"])
    wid = _window(c, cell, "back")
    code = c.get("/api/exam-section", headers=stu).json()["backlogs"][0]["code"]
    cid = c.post("/api/exam-section/backs", json={"window_id": wid, "codes": [code]}, headers=stu).json()["charge_id"]
    receipt = _pay_online(c, stu, cid)
    assert c.get(f"/api/charges/{cid}", headers=stu).json()["status"] == "paid"
    r = c.post(f"/api/counter/payments/{receipt}/reverse", json={"note": "wrong student"}, headers=admin)
    assert r.status_code == 200, r.text
    assert c.get(f"/api/charges/{cid}", headers=stu).json()["status"] == "awaiting"
    assert c.get("/api/exam-section", headers=stu).json()["registrations"][0]["status"] == "awaiting_payment"


def test_recheck_fees_per_subject_with_and_without_photocopy(school):
    db, acc, c = school
    me = db.scalar(select(Student).where(Student.registration_no == acc["student (hosteller)"]))
    _results(db, me, {0: 41, 1: 70})
    stu, cell, accts = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["exam cell"]), sign_in(c, acc["accounts"])
    wid = _window(c, cell, "recheck")
    subs = c.get("/api/exam-section/recheck-subjects", headers=stu).json()["items"]
    assert len(subs) >= 2
    a, b = subs[0]["code"], subs[1]["code"]
    r = c.post("/api/exam-section/rechecks", json={"window_id": wid, "items": [{"code": a, "copy": True}, {"code": b, "copy": False}]}, headers=stu)
    assert r.status_code == 201, r.text
    assert r.json()["amount"] == 560 + 500
    assert {i["code"]: i["fee"] for i in r.json()["items"]} == {a: 560, b: 500}
    cid = r.json()["charge_id"]
    assert c.get("/api/exam-cell/rechecks", headers=cell).json()["items"] == []  # not paid yet

    # pay in cash at the Accounts counter instead of online
    reg_no = acc["student (hosteller)"]
    open_ = c.get(f"/api/counter/charges/{reg_no}", headers=accts).json()["items"]
    assert [x["id"] for x in open_] == [cid]
    paid = c.post("/api/counter/charges/pay", json={"registration_no": reg_no, "charge_id": cid, "mode": "cash"}, headers=accts)
    assert paid.status_code == 201, paid.text
    assert c.post("/api/counter/charges/pay", json={"registration_no": reg_no, "charge_id": cid, "mode": "cash"}, headers=accts).status_code == 422

    q = c.get("/api/exam-cell/rechecks", headers=cell).json()["items"]
    assert {x["code"] for x in q} == {a, b}
    first = next(x for x in q if x["code"] == a)
    assert first["old_marks"] is not None
    done = c.post(f"/api/exam-cell/rechecks/{first['id']}/result", json={"new_marks": first["old_marks"] + 6, "note": "totalling error"}, headers=cell)
    assert done.status_code == 200 and done.json()["outcome"] == "changed"
    assert c.post(f"/api/exam-cell/rechecks/{first['id']}/copy-ready", headers=cell).json()["copy_ready"] is True
    plain = next(x for x in q if x["code"] == b)
    assert c.post(f"/api/exam-cell/rechecks/{plain['id']}/copy-ready", headers=cell).status_code == 422  # no photocopy was bought
    assert c.post(f"/api/exam-cell/rechecks/{first['id']}/result", json={"new_marks": 1}, headers=stu).status_code == 403
    mine = c.get("/api/exam-section", headers=stu).json()["rechecks"]
    assert {x["status"] for x in mine} == {"done", "paid"}
    # the same subject cannot be asked for twice
    again = c.post("/api/exam-section/rechecks", json={"window_id": wid, "items": [{"code": a}]}, headers=stu)
    assert again.status_code == 422


def test_rates_are_editable_data_and_scoped(school):
    db, acc, c = school
    me = db.scalar(select(Student).where(Student.registration_no == acc["student (hosteller)"]))
    _results(db, me, {0: 50})
    stu, cell, accts = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["exam cell"]), sign_in(c, acc["accounts"])
    wid = _window(c, cell, "recheck")
    table = {r["code"]: r["amount"] for r in c.get("/api/rates", headers=stu).json()["items"]}
    assert table["back_exam"] == 200 and table["recheck"] == 500 and table["recheck_copy"] == 560
    assert c.post("/api/rates", json={"code": "recheck", "amount": 600}, headers=stu).status_code == 403
    assert c.post("/api/rates", json={"code": "recheck", "amount": 600}, headers=cell).status_code == 403
    assert c.post("/api/rates", json={"code": "recheck", "amount": 650, "admission_year": me.first_admission_date.year}, headers=accts).status_code == 201
    code = c.get("/api/exam-section/recheck-subjects", headers=stu).json()["items"][0]["code"]
    r = c.post("/api/exam-section/rechecks", json={"window_id": wid, "items": [{"code": code}]}, headers=stu)
    assert r.json()["amount"] == 650  # the year-specific rate wins over the default


def test_service_desk_with_a_fee_goes_to_accounts_then_to_the_section(school):
    db, acc, c = school
    stu, clerk, cell = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["clerk"]), sign_in(c, acc["exam cell"])
    r = c.post("/api/service/id_card_lost", json={"answers": {"what": "Lost", "when": date.today().isoformat()}}, headers=stu)
    assert r.status_code == 201, r.text
    req = r.json()
    assert req["status"] == "awaiting_payment" and req["charge"]["amount"] == 100
    assert c.get("/api/sections/admin_office/queue", headers=clerk).json()["items"] == []  # nothing before it is paid
    assert c.post("/api/service/id_card_lost", json={"answers": {"what": "Lost", "when": date.today().isoformat()}}, headers=stu).status_code == 422  # still open
    _pay_online(c, stu, req["charge"]["id"])
    q = c.get("/api/sections/admin_office/queue", headers=clerk).json()["items"]
    assert [x["reference"] for x in q] == [req["reference"]]
    assert c.get("/api/sections/admin_office/queue", headers=cell).status_code == 403  # another section's staff
    assert c.post(f"/api/service/{req['id']}/act", json={"action": "complete"}, headers=cell).status_code == 403
    assert c.post(f"/api/service/{req['id']}/act", json={"action": "ask_info"}, headers=clerk).status_code == 422  # needs a note
    assert c.post(f"/api/service/{req['id']}/act", json={"action": "ask_info", "note": "Bring the old card if you have it"}, headers=clerk).json()["status"] == "needs_info"
    assert c.post(f"/api/service/{req['id']}/reply", json={"text": "I do not have it"}, headers=stu).status_code == 200
    assert c.post(f"/api/service/{req['id']}/act", json={"action": "complete", "note": "Collect from the office"}, headers=clerk).json()["status"] == "completed"
    assert db.scalar(select(Notification).where(Notification.template == "section.update"))
    mine = c.get("/api/service", headers=stu).json()["items"]
    assert mine[0]["status"] == "completed" and len(mine[0]["history"]) >= 4
    bad = c.post("/api/service/id_card_new", json={"answers": {}}, headers=stu)
    assert bad.status_code == 422  # the reason is required
    assert c.post("/api/service/nonsense", json={"answers": {}}, headers=stu).status_code == 422


def test_scholarship_application_is_tracked_and_a_free_request_needs_no_payment(school):
    db, acc, c = school
    stu = sign_in(c, acc["student (hosteller)"])
    r = c.post("/api/service/scholarship_apply", json={"answers": {"scheme": "Merit", "family_income": "180000", "category": "General"}}, headers=stu)
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "submitted" and r.json()["charge"] is None
    me = db.scalar(select(Student).where(Student.registration_no == acc["student (hosteller)"]))
    assert db.scalar(select(Scholarship).where(Scholarship.student_id == me.id, Scholarship.scheme == "Merit"))
    assert c.post("/api/service/scholarship_apply", json={"answers": {"scheme": "Merit", "family_income": "-5", "category": "General"}}, headers=stu).status_code == 422
    cancel = c.post(f"/api/service/{r.json()['id']}/cancel", headers=stu)
    assert cancel.json()["status"] == "cancelled"


def test_the_hub_shows_each_person_only_their_sections(school):
    db, acc, c = school
    stu, cell, tech, accts = (sign_in(c, acc[k]) for k in ("student (hosteller)", "exam cell", "tech admin", "accounts"))
    keys = [s["key"] for s in c.get("/api/sections", headers=stu).json()["sections"]]
    assert "exams" in keys and "accounts" in keys and "admin_office" in keys and "placement" in keys
    exam_page = c.get("/api/sections/exams", headers=stu).json()
    assert {f["to"] for f in exam_page["features"]} >= {"/exams/backs", "/exams/recheck", "/results"}
    hub = c.get("/api/sections", headers=cell).json()
    assert "exams" in hub["open"] and "admin_office" not in hub["open"]
    assert c.get("/api/sections/exams", headers=cell).json()["works_here"] is True
    assert c.get("/api/sections/hr", headers=stu).status_code == 404
    assert c.get("/api/system", headers=tech).status_code == 200
    assert c.get("/api/system", headers=cell).status_code == 403
    assert c.post("/api/system/verify-audit", headers=tech).json()["ok"] is True
    assert c.get("/api/sections", headers=accts).status_code == 200


def test_staff_ask_sections_and_cannot_decide_their_own_request(school):
    db, acc, c = school
    fac, hr, stu = sign_in(c, acc["faculty"]), sign_in(c, acc["hr officer"]), sign_in(c, acc["student (hosteller)"])
    page = c.get("/api/sections/hr", headers=fac).json()
    assert "staff_leave" in {t["key"] for t in page["types"]} and "queue" not in page
    assert c.post("/api/service/staff_leave", json={"answers": {"type": "Casual"}}, headers=fac).status_code == 422  # dates and reason needed
    ok = {"type": "Casual", "from": date.today().isoformat(), "to": date.today().isoformat(), "reason": "Family function"}
    r = c.post("/api/service/staff_leave", json={"answers": ok}, headers=fac)
    assert r.status_code == 201, r.text
    assert c.post("/api/service/staff_leave", json={"answers": ok}, headers=stu).status_code == 422  # students cannot ask HR for staff leave
    assert c.post("/api/service/id_card_lost", json={"answers": {"what": "Lost", "when": date.today().isoformat()}}, headers=fac).status_code == 422  # a student-only request
    assert c.get("/api/sections/hr/queue", headers=fac).status_code == 403
    q = c.get("/api/sections/hr/queue", headers=hr).json()["items"]
    assert [x["reference"] for x in q] == [r.json()["reference"]] and q[0]["from_staff"] is True
    done = c.post(f"/api/service/{r.json()['id']}/act", json={"action": "complete", "note": "Approved"}, headers=hr)
    assert done.status_code == 200 and done.json()["status"] == "completed"
    assert c.get("/api/service", headers=fac).json()["items"][0]["status"] == "completed"
    # the officer's own request cannot be decided by the same officer
    own = c.post("/api/service/staff_leave", json={"answers": ok}, headers=hr).json()
    assert c.post(f"/api/service/{own['id']}/act", json={"action": "complete"}, headers=hr).status_code == 403
    # a stores requisition goes to a different section
    req = c.post("/api/service/requisition", json={"answers": {"item": "Whiteboard markers", "quantity": "40", "justification": "Labs"}}, headers=fac)
    assert req.status_code == 201 and req.json()["section"] == "stores"
    assert c.get("/api/sections/stores/queue", headers=hr).status_code == 403


def test_id_card_wallet_search_and_section_notices(school):
    db, acc, c = school
    stu, guard, hr = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["guard"]), sign_in(c, acc["hr officer"])
    card = c.get("/api/me/id-card", headers=stu).json()
    assert card["key"] == acc["student (hosteller)"] and card["code"].startswith("ID1.student.")
    v = c.get(f"/api/id/verify/{card['code']}", headers=guard).json()
    assert v["valid"] is True and v["name"] == card["name"]
    assert c.get(f"/api/id/verify/{card['code']}", headers=stu).status_code == 403
    forged = card["code"][:-2] + "xx"
    assert c.get(f"/api/id/verify/{forged}", headers=guard).json()["valid"] is False
    w = c.get("/api/me/wallet", headers=stu).json()
    assert set(w) == {"receipts", "tickets", "certificates"}
    assert c.get("/api/me/wallet", headers=guard).status_code == 403
    found = c.get("/api/search?q=exam", headers=stu).json()["groups"]
    assert any(g["title"] == "Sections" for g in found)
    assert c.get("/api/search?q=x", headers=stu).json()["groups"] == []  # too short
    assert c.post("/api/sections/hr/notices", json={"title": "Payroll cut-off", "body": "Claims by the 20th."}, headers=stu).status_code == 403
    assert c.post("/api/sections/hr/notices", json={"title": "Payroll cut-off", "body": "Claims by the 20th."}, headers=hr).status_code == 201
    assert c.get("/api/sections/hr/notices", headers=stu).json()["items"][0]["title"] == "Payroll cut-off"
    assert c.get("/api/sections/exams", headers=stu).json()["notices"] == []
