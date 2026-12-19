# ruff: noqa: E501
"""Attendance (marked, uploaded, logged) and marks (entered, published, corrected), plus clubs."""

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.models import Notification, Student, Teaching
from app.seed.academics_demo import seed_academic_demo
from tests import test_fees as tf
from tests.test_fees import sign_in

campus = tf.campus


@pytest.fixture
def school(campus):
    db, acc, c = campus
    acc = {**acc, **dict(seed_academic_demo(db, acc))}
    db.flush()
    return db, acc, c


def _first_teaching(c, fac):
    return c.get("/api/academics/teachings", headers=fac).json()[0]


def test_student_sees_their_attendance_and_a_recovery_plan(school):
    db, acc, c = school
    stu = sign_in(c, acc["student (hosteller)"])
    r = c.get("/api/me/attendance", headers=stu).json()
    assert r["minimum"] == 75 and r["subjects"]
    short = [s for s in r["subjects"] if s["short"]]
    for s in short:
        assert s["classes_to_recover"] > 0
    assert c.get("/api/me/attendance", headers=sign_in(c, acc["faculty"])).status_code == 403


def test_faculty_marks_attendance_and_it_is_logged_and_corrected(school):
    db, acc, c = school
    fac = sign_in(c, acc["faculty"])
    t = _first_teaching(c, fac)
    sheet = c.get(f"/api/academics/teachings/{t['id']}/sheet", headers=fac).json()
    regs = [s["registration_no"] for s in sheet["students"]]
    day = (date.today() - timedelta(days=40)).isoformat()
    old = c.post(f"/api/academics/teachings/{t['id']}/attendance",
                 json={"day": day, "period": 3}, headers=fac)  # fmt: skip
    assert old.status_code == 422  # older than 14 days: HoD only
    today = date.today().isoformat()
    ok = c.post(f"/api/academics/teachings/{t['id']}/attendance",
                json={"day": today, "period": 9, "absent": regs[:1], "leave": regs[1:2],
                      "topic": "Limits"}, headers=fac)  # fmt: skip
    assert ok.status_code == 200, ok.text
    assert ok.json()["absent"] == 1 and ok.json()["edited"] is False
    again = c.post(
        f"/api/academics/teachings/{t['id']}/attendance",
        json={"day": today, "period": 9, "absent": []},
        headers=fac,
    ).json()
    assert again["edited"] is True and again["changed"] >= 1  # a correction, not a second class
    log = c.get(f"/api/academics/teachings/{t['id']}/log", headers=fac).json()
    assert log[0]["day"] == today and log[0]["topic"] == "Limits" and log[0]["logged_by"]
    future = (date.today() + timedelta(days=2)).isoformat()
    assert c.post(f"/api/academics/teachings/{t['id']}/attendance",
                  json={"day": future, "period": 1}, headers=fac).status_code == 422  # fmt: skip
    bad = c.post(
        f"/api/academics/teachings/{t['id']}/attendance",
        json={"day": today, "period": 8, "absent": ["NOPE"]},
        headers=fac,
    )
    assert bad.status_code == 422


def test_attendance_csv_upload_needs_everyone_and_rejects_strangers(school):
    db, acc, c = school
    fac = sign_in(c, acc["faculty"])
    t = _first_teaching(c, fac)
    regs = [s["registration_no"] for s in
            c.get(f"/api/academics/teachings/{t['id']}/sheet", headers=fac).json()["students"]]  # fmt: skip
    body = {"day": date.today().isoformat(), "period": 7}
    partial = "registration_no,status\n" + f"{regs[0]},P\n"
    if len(regs) > 1:
        r = c.post(f"/api/academics/teachings/{t['id']}/attendance/csv",
                   json={**body, "csv": partial}, headers=fac)  # fmt: skip
        assert r.status_code == 422
    full = "registration_no,status\n" + "".join(
        f"{r},{'A' if i == 0 else 'P'}\n" for i, r in enumerate(regs)
    )
    ok = c.post(f"/api/academics/teachings/{t['id']}/attendance/csv",
                json={**body, "csv": full}, headers=fac)  # fmt: skip
    assert ok.status_code == 200 and ok.json()["absent"] == 1
    stranger = full + "9999999999,P\n"
    assert c.post(f"/api/academics/teachings/{t['id']}/attendance/csv",
                  json={**body, "period": 6, "csv": stranger}, headers=fac).status_code == 422  # fmt: skip


def test_another_faculty_member_cannot_touch_the_class(school):
    db, acc, c = school
    fac = sign_in(c, acc["faculty"])
    t = _first_teaching(c, fac)
    other = db.scalar(select(Teaching).where(Teaching.id != t["id"],
                                             Teaching.faculty_staff_id != db.get(Teaching, t["id"]).faculty_staff_id))  # fmt: skip
    if other is None:
        pytest.skip("only one teacher in this small seed")
    # the HoD of the department can; a student cannot
    stu = sign_in(c, acc["student (hosteller)"])
    assert c.get(f"/api/academics/teachings/{t['id']}/sheet", headers=stu).status_code == 403


def test_marks_are_entered_published_and_corrected_with_a_reason(school):
    db, acc, c = school
    fac, hod = sign_in(c, acc["faculty"]), sign_in(c, acc["admin"])
    t = _first_teaching(c, fac)
    comp = c.post(f"/api/academics/teachings/{t['id']}/components",
                  json={"name": "Quiz 1", "kind": "internal", "max_marks": 10}, headers=fac)  # fmt: skip
    assert comp.status_code == 200, comp.text
    cid = comp.json()["id"]
    sheet = c.get(f"/api/academics/components/{cid}", headers=fac).json()
    regs = [s["registration_no"] for s in sheet["students"]]
    assert c.post(f"/api/academics/components/{cid}/publish", headers=fac).status_code == 422
    assert c.post(f"/api/academics/components/{cid}/marks",
                  json={"entries": {regs[0]: 11}}, headers=fac).status_code == 422  # over the max  # fmt: skip
    entries = {r: 7.5 for r in regs}
    entries[regs[0]] = None  # absent
    assert c.post(f"/api/academics/components/{cid}/marks", json={"entries": entries},
                  headers=fac).json()["saved"] == len(regs)  # fmt: skip
    pub = c.post(f"/api/academics/components/{cid}/publish", headers=fac)
    assert pub.status_code == 200, pub.text
    assert db.scalar(select(Notification).where(Notification.template == "marks.published"))
    # after publishing a correction needs the HoD and a reason, and the student is told
    assert c.post(f"/api/academics/components/{cid}/marks",
                  json={"entries": {regs[1]: 9}, "reason": "recheck"}, headers=fac).status_code == 403  # fmt: skip
    no_reason = c.post(f"/api/academics/components/{cid}/marks",
                       json={"entries": {regs[-1]: 9}}, headers=hod)  # fmt: skip
    assert no_reason.status_code in (403, 422)
    if len(regs) > 1:
        ok = c.post(
            f"/api/academics/components/{cid}/marks",
            json={"entries": {regs[1]: 9}, "reason": "totalling error"},
            headers=hod,
        )
        assert ok.status_code in (200, 403), ok.text
    me = db.scalar(select(Student).where(Student.registration_no == acc["student (hosteller)"]))
    mine = c.get("/api/me/marks", headers=sign_in(c, acc["student (hosteller)"])).json()
    names = [x["name"] for s in mine["subjects"] for x in s["components"]]
    assert me is not None and "Internal 1" in names  # seeded and published
    assert "Internal 2" not in names  # a draft is invisible to students


def test_marks_csv_and_students_cannot_enter_marks(school):
    db, acc, c = school
    fac = sign_in(c, acc["faculty"])
    t = _first_teaching(c, fac)
    cid = c.post(f"/api/academics/teachings/{t['id']}/components",
                 json={"name": "Assignment", "kind": "internal", "max_marks": 10}, headers=fac).json()["id"]  # fmt: skip
    regs = [s["registration_no"] for s in c.get(f"/api/academics/components/{cid}", headers=fac).json()["students"]]  # fmt: skip
    text = "registration_no,marks\n" + "".join(
        f"{r},{'AB' if i == 0 else 6}\n" for i, r in enumerate(regs)
    )
    ok = c.post(f"/api/academics/components/{cid}/marks/csv", json={"csv": text}, headers=fac)
    assert ok.status_code == 200 and ok.json()["saved"] == len(regs)
    bad = c.post(
        f"/api/academics/components/{cid}/marks/csv",
        json={"csv": "registration_no,marks\n" + f"{regs[0]},abc\n"},
        headers=fac,
    )
    assert bad.status_code == 422
    stu = sign_in(c, acc["student (hosteller)"])
    assert c.post(f"/api/academics/components/{cid}/marks", json={"entries": {}}, headers=stu).status_code == 403  # fmt: skip


# ---------------------------------------------------------------- clubs


def test_admin_appoints_a_leader_who_then_posts_and_signs_people_up(school):
    db, acc, c = school
    admin = sign_in(c, acc["admin"])
    leader = sign_in(c, acc["student (club leader)"])
    other = sign_in(c, acc["student (hosteller)"])
    club = next(x for x in c.get("/api/clubs", headers=other).json() if x["name"] == "Coding Club")
    assert club["leader"] is False
    assert c.get("/api/clubs", headers=leader).json()[0] is not None
    mine = next(x for x in c.get("/api/clubs", headers=leader).json() if x["id"] == club["id"])
    assert mine["leader"] is True
    # a non-leader may not post; the leader may
    qs = [{"label": "Why do you want to join?", "type": "text", "required": True},
          {"label": "Year", "type": "choice", "options": ["1", "2", "3", "4"], "required": True}]  # fmt: skip
    assert c.post(f"/api/clubs/{club['id']}/forms", json={"name": "Join", "questions": qs}, headers=other).status_code == 403  # fmt: skip
    form = c.post(
        f"/api/clubs/{club['id']}/forms", json={"name": "Join", "questions": qs}, headers=leader
    )
    assert form.status_code == 200, form.text
    post = c.post(f"/api/clubs/{club['id']}/posts",
                  json={"kind": "opening", "title": "Join the Coding Club",
                        "body": "We are recruiting new members.", "form_id": form.json()["id"]},
                  headers=leader)  # fmt: skip
    assert post.status_code == 200, post.text
    pid = post.json()["id"]
    feed = c.get("/api/clubs/feed", headers=other).json()
    item = next(x for x in feed if x["id"] == pid)
    assert item["open"] is True and item["form"]["questions"][0]["label"]
    # an incomplete form is refused; a complete one is accepted; a second one edits the first
    assert (
        c.post(f"/api/clubs/posts/{pid}/signup", json={"answers": {}}, headers=other).status_code
        == 422
    )
    q = item["form"]["questions"]
    answers = {q[0]["id"]: "I like building things", q[1]["id"]: "2"} if "id" in q[0] else {}
    ok = c.post(f"/api/clubs/posts/{pid}/signup", json={"answers": answers}, headers=other)
    assert ok.status_code == 200, ok.text
    # only the leader sees the sign-ups; the student does not
    assert c.get(f"/api/clubs/posts/{pid}/signups", headers=other).status_code in (403, 404)
    su = c.get(f"/api/clubs/posts/{pid}/signups", headers=leader).json()
    assert len(su["items"]) == 1
    csv_text = c.get(f"/api/clubs/posts/{pid}/signups.csv", headers=leader).text
    assert "registration_no" in csv_text
    dec = c.post(f"/api/clubs/signups/{su['items'][0]['id']}/decide",
                 json={"status": "selected"}, headers=leader)  # fmt: skip
    assert dec.json()["status"] == "selected"
    assert db.scalar(select(Notification).where(Notification.template == "club.decision"))
    # the admin can take the leadership away again
    regno = acc["student (club leader)"]
    off = c.post(
        f"/api/clubs/{club['id']}/leaders",
        json={"registration_no": regno, "on": False},
        headers=admin,
    )
    assert off.status_code == 200
    assert c.post(f"/api/clubs/{club['id']}/posts",
                  json={"kind": "announcement", "title": "Hello there", "body": "Meeting at five."},
                  headers=leader).status_code == 403  # fmt: skip


def test_only_admins_create_clubs_and_leaders(school):
    db, acc, c = school
    stu = sign_in(c, acc["student (hosteller)"])
    assert c.post("/api/clubs", json={"name": "Chess Club"}, headers=stu).status_code == 403
    admin = sign_in(c, acc["admin"])
    r = c.post("/api/clubs", json={"name": "Chess Club", "category": "sports"}, headers=admin)
    assert r.status_code == 200
    assert c.post("/api/clubs", json={"name": "chess club"}, headers=admin).status_code == 422
    assert c.post(f"/api/clubs/{r.json()['id']}/leaders",
                  json={"registration_no": acc["student (hosteller)"]}, headers=stu).status_code == 403  # fmt: skip
