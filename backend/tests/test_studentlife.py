# ruff: noqa: E501, F811, F401
"""Timetable, leave, exams, assignments, mess, library, lost and found, placements, calendar."""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select

from app.models import AttendanceMark, Branch, ClassSession, Notification, Student
from tests.test_academics import campus, school  # noqa: F401, F811
from tests.test_fees import sign_in


def _iso(d):
    return d.isoformat()


def test_timetable_shows_classes_and_a_cancellation(school):
    db, acc, c = school
    stu, fac = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["faculty"])
    wk = c.get("/api/timetable", headers=stu).json()["days"]
    assert any(d["classes"] for d in wk)
    t = c.get("/api/academics/teachings", headers=fac).json()[0]
    monday = date.today() + timedelta(days=(7 - date.today().weekday()) % 7 or 7)
    r = c.post(
        f"/api/academics/teachings/{t['id']}/notices",
        json={
            "kind": "cancelled",
            "title": "Class cancelled, teacher on duty",
            "on_date": _iso(monday),
        },
        headers=fac,
    )
    assert r.status_code == 200, r.text
    days = c.get(f"/api/timetable?start={_iso(monday)}", headers=stu).json()["days"]
    cancelled = [x for d in days for x in d["classes"] if x["cancelled"]]
    assert cancelled and cancelled[0]["code"] == t["code"]
    assert db.scalar(select(Notification).where(Notification.template == "class.notice"))
    assert (
        c.post(
            f"/api/academics/teachings/{t['id']}/notices",
            json={"kind": "cancelled", "title": "No day given"},
            headers=fac,
        ).status_code
        == 422
    )
    # two classes cannot share a period for one section
    mine = c.get("/api/academics/teachings", headers=fac).json()
    assert (
        c.post(
            f"/api/academics/teachings/{t['id']}/timetable",
            json={"slots": [{"weekday": 0, "period": 1}, {"weekday": 0, "period": 1}]},
            headers=fac,
        ).status_code
        == 422
    )
    assert mine


def test_leave_turns_absence_into_leave_and_is_decided_by_the_proctor_only(school):
    db, acc, c = school
    me = db.scalar(select(Student).where(Student.registration_no == acc["student (hosteller)"]))
    absent = db.scalars(
        select(ClassSession.day).join(AttendanceMark, AttendanceMark.session_id == ClassSession.id)
        .where(AttendanceMark.student_id == me.id, AttendanceMark.status == "A").order_by(ClassSession.day.desc())
    ).first()  # fmt: skip
    assert absent is not None
    stu, proctor = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["proctor"])
    other = sign_in(c, acc["student (day scholar)"])
    bad = c.post(
        "/api/leave",
        json={
            "type": "medical",
            "from_day": _iso(absent),
            "to_day": _iso(absent + timedelta(days=5)),
            "reason": "Typhoid, rest advised",
        },
        headers=stu,
    )
    assert bad.status_code == 422  # over 3 days of medical leave needs the doctor's name
    ok = c.post(
        "/api/leave",
        json={
            "type": "medical",
            "from_day": _iso(absent),
            "to_day": _iso(absent),
            "reason": "Fever, doctor advised rest",
        },
        headers=stu,
    )
    assert ok.status_code == 201, ok.text
    ref = ok.json()["reference"]
    assert (
        c.post(
            "/api/leave",
            json={
                "type": "personal",
                "from_day": _iso(absent),
                "to_day": _iso(absent),
                "reason": "overlapping again",
            },
            headers=stu,
        ).status_code
        == 422
    )
    assert c.get(f"/api/leave/{ref}", headers=other).status_code == 404
    assert (
        c.post(f"/api/leave/{ref}/actions", json={"action": "reject"}, headers=proctor).status_code
        == 422
    )  # a reason is needed
    assert (
        c.post(f"/api/leave/{ref}/actions", json={"action": "approve"}, headers=stu).status_code
        == 403
    )
    done = c.post(f"/api/leave/{ref}/actions", json={"action": "approve"}, headers=proctor)
    assert done.status_code == 200 and done.json()["status"] == "approved"
    db.expire_all()
    marks = db.scalars(
        select(AttendanceMark.status).join(ClassSession, ClassSession.id == AttendanceMark.session_id)
        .where(AttendanceMark.student_id == me.id, ClassSession.day == absent)
    ).all()  # fmt: skip
    assert "A" not in marks and "L" in marks  # absences on those days are now leave


def test_exam_registration_withholds_short_attendance_until_the_hod_allows(school):
    db, acc, c = school
    stu, admin, fac = (
        sign_in(c, acc["student (hosteller)"]),
        sign_in(c, acc["admin"]),
        sign_in(c, acc["faculty"]),
    )
    exams = c.get("/api/exams", headers=stu).json()
    assert exams and exams[0]["papers"]
    eid = exams[0]["id"]
    r = c.post(f"/api/exams/{eid}/register", headers=stu).json()
    assert (
        r["status"] == "withheld" and "attendance" in r["reason"]
    )  # the demo student is short in one subject
    assert c.get(f"/api/exams/{eid}/hall-ticket", headers=stu).status_code == 422
    reg = acc["student (hosteller)"]
    assert (
        c.post(
            f"/api/exam-admin/{eid}/override",
            json={"registration_no": reg, "note": "medical condonation"},
            headers=stu,
        ).status_code
        == 403
    )
    assert (
        c.post(
            f"/api/exam-admin/{eid}/override",
            json={"registration_no": reg, "note": "medical condonation"},
            headers=admin,
        ).status_code
        == 200
    )
    ticket = c.get(f"/api/exams/{eid}/hall-ticket", headers=stu)
    assert ticket.status_code == 200, ticket.text
    code = ticket.json()["code"]
    v = c.get(f"/api/exams/verify/{code}", headers=fac).json()
    assert v["valid"] is True and v["registration_no"] == reg
    forged = c.get(f"/api/exams/verify/{code[:-3]}abc", headers=fac)
    assert forged.status_code == 422
    assert c.get(f"/api/exams/verify/{code}", headers=stu).status_code == 403
    assert (
        c.get("/api/me/results", headers=stu).json()["semesters"] == []
    )  # no semester paper published yet


def test_exam_admin_creates_a_schedule_and_rejects_clashes(school):
    db, acc, c = school
    admin = sign_in(c, acc["admin"])
    me = db.scalar(select(Student).where(Student.registration_no == acc["student (hosteller)"]))
    e = c.post(
        "/api/exam-admin",
        json={
            "name": "End-semester examination",
            "kind": "semester",
            "branch_id": me.branch_id,
            "semester": 1,
        },
        headers=admin,
    )
    assert e.status_code == 200, e.text
    eid = e.json()["id"]
    assert (
        c.post(f"/api/exam-admin/{eid}/status", json={"status": "open"}, headers=admin).status_code
        == 422
    )  # no papers yet
    subj = c.get("/api/academics/setup", headers=admin).json()["subjects"]
    s1, s2 = subj[0]["id"], subj[1]["id"]
    day = _iso(date.today() + timedelta(days=40))
    assert (
        c.post(
            f"/api/exam-admin/{eid}/papers",
            json={"subject_id": s1, "day": day, "start": "10:00"},
            headers=admin,
        ).status_code
        == 200
    )
    assert (
        c.post(
            f"/api/exam-admin/{eid}/papers",
            json={"subject_id": s2, "day": day, "start": "10:00"},
            headers=admin,
        ).status_code
        == 422
    )
    assert (
        c.post(
            f"/api/exam-admin/{eid}/papers",
            json={"subject_id": s2, "day": day, "start": "25:00"},
            headers=admin,
        ).status_code
        == 422
    )
    assert (
        c.post(f"/api/exam-admin/{eid}/status", json={"status": "open"}, headers=admin).status_code
        == 200
    )
    assert Branch is not None


def test_assignments_submit_late_rules_and_grading(school):
    db, acc, c = school
    stu, fac = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["faculty"])
    mine = c.get("/api/assignments", headers=stu).json()
    assert mine and mine[0]["can_submit"] and mine[0]["mine"] if "mine" in mine[0] else True
    aid = mine[0]["id"]
    assert c.post(f"/api/assignments/{aid}/submit", json={}, headers=stu).status_code == 422
    assert (
        c.post(
            f"/api/assignments/{aid}/submit", json={"link": "javascript:alert(1)"}, headers=stu
        ).status_code
        == 422
    )
    ok = c.post(
        f"/api/assignments/{aid}/submit",
        json={"answer": "Done, see attached", "link": "https://example.org/work"},
        headers=stu,
    )
    assert ok.status_code == 200 and ok.json()["late"] is False
    sheet = c.get(f"/api/assignments/{aid}/submissions", headers=fac).json()
    row = next(x for x in sheet["students"] if x["registration_no"] == acc["student (hosteller)"])
    assert row["submitted"] is True
    assert (
        c.post(
            f"/api/assignments/{aid}/grade",
            json={"registration_no": acc["student (hosteller)"], "marks": 99},
            headers=fac,
        ).status_code
        == 422
    )
    g = c.post(
        f"/api/assignments/{aid}/grade",
        json={"registration_no": acc["student (hosteller)"], "marks": 8, "feedback": "Good"},
        headers=fac,
    )
    assert g.status_code == 200
    assert (
        c.post(
            f"/api/assignments/{aid}/submit", json={"answer": "changing it"}, headers=stu
        ).status_code
        == 422
    )  # already marked
    seen = c.get("/api/assignments", headers=stu).json()[0]["mine"]
    assert seen["marks"] == 8 and seen["feedback"] == "Good"
    assert (
        c.post(
            f"/api/assignments/{aid}/grade",
            json={"registration_no": acc["student (hosteller)"], "marks": 5},
            headers=stu,
        ).status_code
        == 403
    )
    past = c.post(
        f"/api/academics/teachings/{c.get('/api/academics/teachings', headers=fac).json()[0]['id']}/assignments",
        json={
            "title": "Backdated work",
            "due_at": (datetime.now(UTC) - timedelta(days=1)).isoformat(),
        },
        headers=fac,
    )
    assert past.status_code == 422


def test_mess_menu_feedback_and_rebate(school):
    db, acc, c = school
    stu, mgr = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["mess manager"])
    menu = c.get("/api/mess", headers=stu).json()
    assert menu["days"][0]["lunch"] and menu["can_edit"] is False
    assert c.get("/api/mess", headers=sign_in(c, acc["student (day scholar)"])).status_code in (
        403,
        422,
    )  # not a resident
    fb = c.post(
        "/api/mess/feedback",
        json={"day": _iso(date.today()), "meal": "lunch", "rating": 2, "comment": "Dal was cold"},
        headers=stu,
    )
    assert fb.status_code == 200
    assert (
        c.post(
            "/api/mess/feedback",
            json={"day": _iso(date.today() - timedelta(days=9)), "meal": "lunch", "rating": 2},
            headers=stu,
        ).status_code
        == 422
    )
    summary = c.get("/api/mess/feedback", headers=mgr).json()
    assert summary["meals"][0]["average"] == 2.0 and "student" not in str(summary).lower().replace(
        "students", ""
    )  # anonymous
    assert c.get("/api/mess/feedback", headers=stu).status_code == 403
    saved = c.post(
        f"/api/mess/{menu['mess_id']}/menu",
        json={"entries": [{"weekday": 0, "meal": "dinner", "items": "Chicken curry"}]},
        headers=mgr,
    )
    assert saved.status_code == 200
    assert (
        c.post(f"/api/mess/{menu['mess_id']}/menu", json={"entries": []}, headers=stu).status_code
        == 403
    )
    start = date.today() - timedelta(days=5)
    assert (
        c.post(
            "/api/mess/rebates",
            json={
                "from_day": _iso(start),
                "to_day": _iso(start + timedelta(days=1)),
                "reason": "Home visit",
            },
            headers=stu,
        ).status_code
        == 422
    )  # under 3 days
    rb = c.post(
        "/api/mess/rebates",
        json={
            "from_day": _iso(start),
            "to_day": _iso(start + timedelta(days=3)),
            "reason": "Home visit, festival",
        },
        headers=stu,
    )
    assert rb.status_code == 200, rb.text
    rid = rb.json()["id"]
    assert (
        c.post(f"/api/mess/rebates/{rid}/decide", json={"approve": False}, headers=mgr).status_code
        == 422
    )
    assert (
        c.post(f"/api/mess/rebates/{rid}/decide", json={"approve": True}, headers=mgr).json()[
            "status"
        ]
        == "approved"
    )
    assert c.get("/api/mess/rebates", headers=stu).json()[0]["amount"] == 400
    assert db.scalar(select(Notification).where(Notification.template == "mess.rebate"))


def test_library_issue_fine_renew_and_hold(school):
    db, acc, c = school
    stu, lib = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["librarian"])
    books = c.get("/api/library/books?q=Let", headers=stu).json()
    assert books and books[0]["available"] >= 1
    bid = books[0]["id"]
    reg = acc["student (hosteller)"]
    assert (
        c.post(
            "/api/library/issue", json={"registration_no": reg, "book_id": bid}, headers=stu
        ).status_code
        == 403
    )
    iss = c.post("/api/library/issue", json={"registration_no": reg, "book_id": bid}, headers=lib)
    assert iss.status_code == 200, iss.text
    mine = c.get("/api/library/mine", headers=stu).json()
    loan = mine["loans"][0]
    assert loan["can_renew"] and mine["fines_due"] == 0
    assert c.post(f"/api/library/loans/{loan['id']}/renew", headers=stu).status_code == 200
    assert (
        c.post(f"/api/library/loans/{loan['id']}/renew", headers=stu).status_code == 422
    )  # once only
    from app.models import Loan

    ln = db.get(Loan, loan["id"])
    ln.due_on = date.today() - timedelta(days=5)
    db.flush()
    assert c.get("/api/library/mine", headers=stu).json()["loans"][0]["fine"] == 10
    ret = c.post(f"/api/library/loans/{loan['id']}/return", headers=lib).json()
    assert ret["fine"] == 10
    blocked = c.post(
        "/api/library/issue", json={"registration_no": reg, "book_id": books[0]["id"]}, headers=lib
    )
    assert blocked.status_code == 422  # unpaid fine
    assert c.post(f"/api/library/loans/{loan['id']}/fine-paid", headers=lib).status_code == 200
    assert (
        c.post(
            "/api/library/issue", json={"registration_no": reg, "book_id": bid}, headers=lib
        ).status_code
        == 200
    )
    assert c.get(f"/api/library/desk/{reg}", headers=stu).status_code == 403
    assert c.get(f"/api/library/desk/{reg}", headers=lib).json()["loans"]


def test_lost_and_found_claim_and_handover(school):
    db, acc, c = school
    a, b = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["student (day scholar)"])
    p = c.post(
        "/api/lost-found",
        json={
            "kind": "found",
            "title": "Black umbrella",
            "place": "Canteen",
            "day": _iso(date.today()),
            "holding": "With me",
        },
        headers=a,
    )
    assert p.status_code == 200
    iid = p.json()["id"]
    assert c.post(f"/api/lost-found/{iid}/claim", json={"note": "x"}, headers=b).status_code == 422
    assert (
        c.post(
            f"/api/lost-found/{iid}/claim",
            json={"note": "Mine: a red tag on the handle"},
            headers=a,
        ).status_code
        == 422
    )  # your own post
    assert (
        c.post(
            f"/api/lost-found/{iid}/claim",
            json={"note": "Mine: a red tag on the handle"},
            headers=b,
        ).json()["status"]
        == "claimed"
    )
    poster_view = next(x for x in c.get("/api/lost-found", headers=a).json() if x["id"] == iid)
    assert poster_view["claim"]["note"].startswith("Mine")
    other_view = next(x for x in c.get("/api/lost-found", headers=b).json() if x["id"] == iid)
    assert "claim" not in other_view  # only the one handing it over sees the claim
    assert c.post(f"/api/lost-found/{iid}/resolve", json={}, headers=b).status_code == 404
    assert c.post(f"/api/lost-found/{iid}/resolve", json={}, headers=a).json()["status"] == "closed"


def test_placements_post_apply_decide_and_export(school):
    db, acc, c = school
    admin, stu = sign_in(c, acc["admin"]), sign_in(c, acc["student (hosteller)"])
    me = db.scalar(select(Student).where(Student.registration_no == acc["student (hosteller)"]))
    code = me.branch.code
    o = c.post(
        "/api/opportunities",
        json={
            "kind": "placement",
            "company": "Tata Consultancy",
            "title": "Campus drive 2027",
            "branch_codes": [code],
            "min_year": 1,
            "deadline": (datetime.now(UTC) + timedelta(days=5)).isoformat(),
        },
        headers=admin,
    )
    assert o.status_code == 200, o.text
    oid = o.json()["id"]
    assert (
        c.post(
            "/api/opportunities",
            json={"kind": "placement", "company": "X Corp", "title": "Not allowed"},
            headers=stu,
        ).status_code
        == 403
    )
    assert any(x["id"] == oid for x in c.get("/api/opportunities", headers=stu).json())
    assert (
        c.post(
            f"/api/opportunities/{oid}/apply", json={"note": "CGPA 8.1, Python"}, headers=stu
        ).json()["status"]
        == "applied"
    )
    rows = c.get(f"/api/opportunities/{oid}/applicants", headers=admin).json()["items"]
    assert rows[0]["registration_no"] == acc["student (hosteller)"]
    assert c.get(f"/api/opportunities/{oid}/applicants", headers=stu).status_code == 403
    assert (
        "registration_no" in c.get(f"/api/opportunities/{oid}/applicants.csv", headers=admin).text
    )
    assert (
        c.post(
            f"/api/opportunities/{oid}/decide",
            json={"registration_no": acc["student (hosteller)"], "status": "shortlisted"},
            headers=admin,
        ).status_code
        == 200
    )
    assert db.scalar(select(Notification).where(Notification.template == "placement.decision"))
    c.post(f"/api/opportunities/{oid}/close", headers=admin)
    assert (
        c.post(f"/api/opportunities/{oid}/apply", json={"note": "again"}, headers=stu).status_code
        == 422
    )


def test_calendar_pulls_exams_assignments_and_deadlines_together(school):
    db, acc, c = school
    stu = sign_in(c, acc["student (hosteller)"])
    cal = c.get("/api/calendar", headers=stu).json()
    kinds = {x["kind"] for x in cal}
    assert "assignment" in kinds and "internship" in kinds
    assert sorted(cal, key=lambda x: (x["day"], x["time"] or "")) == cal
    assert c.get("/api/calendar", headers=sign_in(c, acc["faculty"])).status_code == 403
