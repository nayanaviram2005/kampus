# ruff: noqa: E501, F811, F401
"""The working sections: hostel, venues, stores, health, alumni, feedback, parent view, my day."""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select, text

from app.models import (
    Bed,
    BedAllotment,
    Block,
    ClubLeader,
    Convocation,
    FeedbackAnswer,
    FeedbackSubmission,
    LabSlot,
    Room,
    ServiceRequest,
    Staff,
    StaffRole,
    Student,
    Teaching,
    TimetableSlot,
)
from tests.test_academics import campus, school  # noqa: F401, F811
from tests.test_fees import sign_in


def _stu(db, reg):
    return db.scalar(select(Student).where(Student.registration_no == reg))


def _hostel_of(db, sid):
    return db.execute(select(Block.hostel_id, Room.id).select_from(BedAllotment).join(Bed, Bed.id == BedAllotment.bed_id).join(Room, Room.id == Bed.room_id).join(Block, Block.id == Room.block_id).where(BedAllotment.student_id == sid, BedAllotment.to_date.is_(None))).first()


def test_room_change_move_and_swap_need_the_right_people(school):
    from app.seed.demo import DEMO_PASSWORD
    from app.services.auth import create_credential

    db, acc, c = school
    me = _stu(db, acc["student (hosteller)"])
    hid, room_id = _hostel_of(db, me.id)
    db.add(Bed(room_id=room_id, label="ZZ"))
    db.flush()
    stu, ward = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["warden"])
    mine = c.get("/api/hostel/me", headers=stu).json()
    assert mine["room"]["hostel_id"] == hid
    free = c.get("/api/hostel/free-beds", headers=stu).json()["items"]
    zz = next(b for b in free if "bed ZZ" in b["label"])
    assert c.post("/api/hostel/changes", json={"kind": "move", "bed_id": 10**8, "reason": "Noisy room"}, headers=stu).status_code == 422
    r = c.post("/api/hostel/changes", json={"kind": "move", "bed_id": zz["bed_id"], "reason": "Noisy room"}, headers=stu)
    assert r.status_code == 201, r.text
    assert c.post("/api/hostel/changes", json={"kind": "move", "bed_id": zz["bed_id"], "reason": "Again please"}, headers=stu).status_code == 422  # one at a time
    assert c.get("/api/hostel/queue", headers=stu).status_code == 403
    q = c.get("/api/hostel/queue", headers=ward).json()
    assert [x["reference"] for x in q["items"]] == [r.json()["reference"]] and q["occupancy"]
    done = c.post(f"/api/hostel/changes/{r.json()['id']}/decide", json={"approve": True}, headers=ward)
    assert done.status_code == 200 and done.json()["status"] == "approved", done.text
    assert c.get("/api/hostel/me", headers=stu).json()["room"]["bed"] == "ZZ"
    assert db.scalar(select(func.count()).select_from(BedAllotment).where(BedAllotment.student_id == me.id, BedAllotment.to_date.is_(None))) == 1
    # a swap with a roommate: the warden must wait for the roommate to agree
    other = db.scalar(select(Student).join(BedAllotment, BedAllotment.student_id == Student.id).join(Bed, Bed.id == BedAllotment.bed_id).join(Room, Room.id == Bed.room_id).join(Block, Block.id == Room.block_id).where(BedAllotment.to_date.is_(None), Block.hostel_id == hid, Student.id != me.id).limit(1))
    create_credential(db, student=other, staff=None, password=DEMO_PASSWORD, must_change=False)
    db.flush()
    assert c.post("/api/hostel/changes", json={"kind": "swap", "swap_with": "0000000000", "reason": "Study partner"}, headers=stu).status_code == 422
    sw = c.post("/api/hostel/changes", json={"kind": "swap", "swap_with": other.registration_no, "reason": "Study partner"}, headers=stu)
    assert sw.status_code == 201, sw.text
    assert c.post(f"/api/hostel/changes/{sw.json()['id']}/decide", json={"approve": True}, headers=ward).status_code == 422  # not agreed yet
    oth = sign_in(c, other.registration_no)
    assert c.get("/api/hostel/me", headers=oth).json()["incoming"]
    assert c.post(f"/api/hostel/changes/{sw.json()['id']}/consent", json={"accept": True}, headers=stu).status_code == 404  # only the roommate can agree
    assert c.post(f"/api/hostel/changes/{sw.json()['id']}/consent", json={"accept": True}, headers=oth).status_code == 200
    before = (_hostel_of(db, me.id), _hostel_of(db, other.id))
    ok = c.post(f"/api/hostel/changes/{sw.json()['id']}/decide", json={"approve": True}, headers=ward)
    assert ok.status_code == 200, ok.text
    db.expire_all()
    after = (_hostel_of(db, me.id), _hostel_of(db, other.id))
    assert after[0][1] == before[1][1] and after[1][1] == before[0][1]  # they swapped rooms


def test_venue_bookings_never_clash_and_students_book_through_their_club(school):
    db, acc, c = school
    est, fac, stu = sign_in(c, acc["estates officer"]), sign_in(c, acc["faculty"]), sign_in(c, acc["student (hosteller)"])
    v = c.post("/api/venues", json={"name": "Seminar Hall 1", "kind": "hall", "capacity": 80}, headers=est)
    assert v.status_code == 201, v.text
    assert c.post("/api/venues", json={"name": "Seminar Hall 1", "kind": "hall", "capacity": 80}, headers=est).status_code == 422
    assert c.post("/api/venues", json={"name": "Hall X", "kind": "hall", "capacity": 10}, headers=fac).status_code == 403
    vid = v.json()["id"]
    start = (datetime.now(UTC) + timedelta(days=2)).replace(hour=10, minute=0, second=0, microsecond=0)
    body = {"venue_id": vid, "starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=2)).isoformat(), "purpose": "Guest lecture", "attendees": 60}
    a = c.post("/api/bookings", json=body, headers=fac)
    assert a.status_code == 201, a.text
    b = c.post("/api/bookings", json={**body, "starts_at": (start + timedelta(hours=1)).isoformat(), "ends_at": (start + timedelta(hours=3)).isoformat(), "purpose": "Quiz"}, headers=fac)
    assert b.status_code == 201  # asking is allowed; both wait for approval
    assert c.post("/api/bookings", json={**body, "attendees": 500}, headers=fac).status_code == 422
    assert c.post("/api/bookings", json=body, headers=stu).status_code == 422  # students book through the club they lead
    assert c.get("/api/bookings/queue", headers=fac).status_code == 403
    queue = c.get("/api/bookings/queue", headers=est).json()["items"]
    assert {x["reference"]: x["clash"] for x in queue}[b.json()["reference"]] is False  # nothing approved yet
    assert c.post(f"/api/bookings/{a.json()['id']}/decide", json={"approve": True}, headers=est).status_code == 200
    clash = c.post(f"/api/bookings/{b.json()['id']}/decide", json={"approve": True}, headers=est)
    assert clash.status_code == 422 and "clashes" in clash.text
    assert c.post("/api/bookings", json={**body, "purpose": "Other"}, headers=fac).status_code == 422  # approved slot is taken now
    assert len(c.get(f"/api/venues/{vid}/schedule?day={start.date().isoformat()}", headers=stu).json()["items"]) == 1
    # the estates officer cannot approve their own booking
    own = c.post("/api/bookings", json={**body, "starts_at": (start + timedelta(days=1)).isoformat(), "ends_at": (start + timedelta(days=1, hours=1)).isoformat(), "purpose": "Own"}, headers=est)
    assert c.post(f"/api/bookings/{own.json()['id']}/decide", json={"approve": True}, headers=est).status_code == 403
    # a club leader may book for the club
    lead = _stu(db, acc["student (club leader)"])
    club = db.scalar(select(ClubLeader.club_id).where(ClubLeader.student_id == lead.id))
    ls = sign_in(c, acc["student (club leader)"])
    mine = c.post("/api/bookings", json={**body, "starts_at": (start + timedelta(days=3)).isoformat(), "ends_at": (start + timedelta(days=3, hours=1)).isoformat(), "club_id": club, "attendees": 20}, headers=ls)
    assert mine.status_code == 201, mine.text
    assert c.post(f"/api/bookings/{mine.json()['id']}/cancel", headers=ls).json()["status"] == "cancelled"


def test_stores_keep_a_history_and_never_go_below_zero(school):
    db, acc, c = school
    st, fac, fac_code = sign_in(c, acc["stores officer"]), sign_in(c, acc["faculty"]), acc["faculty"]
    it = c.post("/api/stores/items", json={"name": "Whiteboard markers", "unit": "box", "quantity": 10, "reorder_level": 4, "location": "Rack 2"}, headers=st)
    assert it.status_code == 201 and it.json()["low"] is False
    iid = it.json()["id"]
    assert c.post("/api/stores/items", json={"name": "Whiteboard markers"}, headers=st).status_code == 422
    assert c.get("/api/stores/items", headers=fac).status_code == 403
    assert c.post(f"/api/stores/items/{iid}/move", json={"change": -11, "reason": "Labs"}, headers=st).status_code == 422
    out = c.post(f"/api/stores/items/{iid}/move", json={"change": -7, "reason": "Issued for labs", "for_staff": fac_code}, headers=st)
    assert out.status_code == 200 and out.json()["quantity"] == 3 and out.json()["low"] is True
    assert [i["name"] for i in c.get("/api/stores/items?low=true", headers=st).json()["items"]] == ["Whiteboard markers"]
    h = c.get(f"/api/stores/items/{iid}/history", headers=st).json()["items"]
    assert [x["change"] for x in h] == [-7, 10] and h[0]["for"]
    assert "Whiteboard markers" in c.get("/api/stores/export.csv", headers=st).text
    assert c.post("/api/stores/assets/NOPE", json={"status": "faulty"}, headers=st).status_code == 404


def test_health_centre_notes_stay_private_and_rest_advice_reaches_the_student(school):
    db, acc, c = school
    hc, stu, other = sign_in(c, acc["health centre"]), sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["student (club leader)"])
    day = (date.today() + timedelta(days=1)).isoformat()
    assert c.post("/api/health-centre/slots", json={"kind": "health", "day": day, "start_hour": 10, "end_hour": 11}, headers=stu).status_code == 403
    made = c.post("/api/health-centre/slots", json={"kind": "health", "day": day, "start_hour": 10, "end_hour": 11}, headers=hc)
    assert made.status_code == 201 and made.json()["created"] == 4
    assert c.post("/api/health-centre/slots", json={"kind": "health", "day": day, "start_hour": 10, "end_hour": 11}, headers=hc).json()["created"] == 0  # no duplicates
    slots = c.get("/api/health-centre/slots?kind=health", headers=stu).json()["items"]
    b = c.post(f"/api/health-centre/slots/{slots[0]['id']}/book", json={"concern": "Fever since two days"}, headers=stu)
    assert b.status_code == 200 and b.json()["status"] == "booked"
    assert c.post(f"/api/health-centre/slots/{slots[1]['id']}/book", json={"concern": "again"}, headers=stu).status_code == 422
    assert c.post(f"/api/health-centre/slots/{slots[0]['id']}/book", json={"concern": "mine"}, headers=other).status_code == 422  # taken
    assert c.post(f"/api/health-centre/slots/{slots[0]['id']}/cancel", headers=other).status_code == 404
    today = c.get(f"/api/health-centre/today?day={day}", headers=hc).json()["items"]
    assert today[0]["concern"] == "Fever since two days" and today[0]["patient"]
    assert c.get("/api/health-centre/today", headers=stu).status_code == 403
    rec = c.post(f"/api/health-centre/slots/{slots[0]['id']}/record", json={"outcome": "done", "note": "Viral fever, paracetamol", "rest_days": 2}, headers=hc)
    assert rec.status_code == 200
    mine = c.get("/api/health-centre/mine", headers=stu).json()["items"][0]
    assert mine["rest_days"] == 2 and "note" not in mine and "Viral" not in str(mine)  # the note never goes back to the patient
    assert c.get("/api/health-centre/mine", headers=other).json()["items"] == []


def test_alumni_register_mentors_only_for_students_and_anonymous_feedback(school):
    db, acc, c = school
    al, stu = sign_in(c, acc["alumni cell"]), sign_in(c, acc["student (hosteller)"])
    a = {"full_name": "Asha Rout", "grad_year": 2018, "branch_code": "cse", "company": "Infosys", "role": "Engineer", "city": "Pune", "email": "asha@example.com", "mentor": True, "topics": ["campus placements"]}
    assert c.post("/api/alumni", json=a, headers=stu).status_code == 403
    assert c.post("/api/alumni", json=a, headers=al).status_code == 201
    assert c.post("/api/alumni", json={**a, "full_name": "Ravi Das", "email": "ravi@example.com", "mentor": False}, headers=al).status_code == 201
    st_view = c.get("/api/alumni", headers=stu).json()["items"]
    assert [x["name"] for x in st_view] == ["Asha Rout"] and "email" not in st_view[0]  # only mentors, no contact details
    full = c.get("/api/alumni", headers=al).json()["items"]
    assert len(full) == 2 and full[0]["email"]
    assert "Ravi Das" in c.get("/api/alumni/export.csv", headers=al).text
    assert c.get("/api/alumni/export.csv", headers=stu).status_code == 403
    # feedback
    me = _stu(db, acc["student (hosteller)"])
    admin = sign_in(c, acc["admin"])
    rnd = c.post("/api/feedback/rounds", json={"section_id": me.section_id, "term": "2026-odd", "closes_on": (date.today() + timedelta(days=5)).isoformat()}, headers=admin)
    assert rnd.status_code == 201, rnd.text
    assert c.post("/api/feedback/rounds", json={"section_id": me.section_id, "term": "2026-odd", "closes_on": (date.today() + timedelta(days=5)).isoformat()}, headers=admin).status_code == 422
    assert c.post("/api/feedback/rounds", json={"section_id": me.section_id, "term": "x", "closes_on": (date.today() + timedelta(days=5)).isoformat()}, headers=stu).status_code == 403
    open_ = c.get("/api/feedback/mine", headers=stu).json()["items"]
    assert open_ and open_[0]["teachings"] is not None
    # teachings for this term may not exist in the demo data; make sure the round has some
    ts = db.scalars(select(Teaching).where(Teaching.section_id == me.section_id)).all()
    for t in ts:
        t.term = "2026-odd"
    db.flush()
    open_ = c.get("/api/feedback/mine", headers=stu).json()["items"]
    tids = [t["teaching_id"] for t in open_[0]["teachings"]]
    assert tids
    assert c.post(f"/api/feedback/{rnd.json()['id']}/submit", json={"answers": [{"teaching_id": tids[0], "rating": 9}]}, headers=stu).status_code == 422
    ans = [{"teaching_id": t, "rating": 4, "comment": "Clear lectures"} for t in tids]
    assert c.post(f"/api/feedback/{rnd.json()['id']}/submit", json={"answers": ans}, headers=stu).status_code == 201
    assert c.post(f"/api/feedback/{rnd.json()['id']}/submit", json={"answers": ans}, headers=stu).status_code == 422  # only once
    res = c.get(f"/api/feedback/rounds/{rnd.json()['id']}/results", headers=admin).json()
    assert res["responses"] == 1 and all(i.get("hidden") for i in res["items"])  # too few answers to show
    # give it enough answers (not linked to anyone) and the average appears
    from app.models import FeedbackAnswer, FeedbackSubmission

    others = db.scalars(select(Student).where(Student.section_id == me.section_id, Student.id != me.id).limit(5)).all()
    for o in others:
        db.add(FeedbackSubmission(round_id=rnd.json()["id"], student_id=o.id))
        for t in tids:
            db.add(FeedbackAnswer(round_id=rnd.json()["id"], teaching_id=t, rating=2))
    db.flush()
    res = c.get(f"/api/feedback/rounds/{rnd.json()['id']}/results", headers=admin).json()
    assert res["responses"] == 1 + len(others)
    if len(others) + 1 >= 5:
        assert all("average" in i for i in res["items"])
    assert c.get(f"/api/feedback/rounds/{rnd.json()['id']}/results", headers=stu).status_code == 403
    # an answer row has no student on it
    assert "student_id" not in {col.name for col in FeedbackAnswer.__table__.columns}


def test_parent_window_is_read_only_expires_and_can_be_closed(school):
    db, acc, c = school
    stu = sign_in(c, acc["student (hosteller)"])
    assert c.post("/api/parent-links", json={"label": "Father", "days": 0}, headers=stu).status_code == 422
    r = c.post("/api/parent-links", json={"label": "Father", "days": 30}, headers=stu)
    assert r.status_code == 201, r.text
    secret = r.json()["secret"]
    v = c.get(f"/api/parent-view/{secret}")  # no sign-in: the secret is the key
    assert v.status_code == 200
    body = v.json()
    assert set(body) >= {"name", "attendance", "fees_outstanding"} and "marks" not in body and "mobile" not in str(body)
    assert c.get("/api/parent-view/not-a-real-secret").status_code == 404
    assert c.get("/api/parent-links", headers=stu).json()["items"][0]["last_seen_at"]
    assert "secret" not in c.get("/api/parent-links", headers=stu).json()["items"][0]  # shown once only
    for _ in range(2):
        assert c.post("/api/parent-links", json={"days": 5}, headers=stu).status_code == 201
    assert c.post("/api/parent-links", json={"days": 5}, headers=stu).status_code == 422  # at most three open
    assert c.post(f"/api/parent-links/{r.json()['id']}/revoke", headers=stu).status_code == 200
    assert c.get(f"/api/parent-view/{secret}").status_code == 404
    assert c.post("/api/parent-links", json={"days": 5}, headers=sign_in(c, acc["faculty"])).status_code == 403


def test_my_day_and_reminder_preference(school):
    db, acc, c = school
    stu = sign_in(c, acc["student (hosteller)"])
    d = c.get("/api/my-day", headers=stu).json()
    assert set(d) >= {"classes", "due_soon", "attention", "upcoming"} and d["date"] == date.today().isoformat()
    assert c.get("/api/my-day", headers=sign_in(c, acc["faculty"])).status_code == 403
    r = c.get("/api/me/reminders", headers=stu).json()
    assert r["sms_also"] is False
    assert c.post("/api/me/reminders", json={"sms_also": True}, headers=stu).json()["sms_also"] is True
    from app.notify.service import channels_for

    me = _stu(db, acc["student (hosteller)"])
    db.refresh(me)
    me.device_type = "smartphone"
    assert channels_for(me) == ("in_app", "sms")
    me.sms_also = False
    assert channels_for(me) == ("in_app",)
    me.device_type = "feature_phone"
    assert channels_for(me) == ("in_app", "sms")


def test_seating_plan_and_invigilation_roster(school):
    db, acc, c = school
    stu, admin, cell, fac = (sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["admin"]), sign_in(c, acc["exam cell"]), sign_in(c, acc["faculty"]))
    exams = c.get("/api/exams", headers=stu).json()
    eid = exams[0]["id"]
    paper_id = exams[0]["papers"][0]["paper_id"]
    assert c.post(f"/api/exam-cell/papers/{paper_id}/seating", json={"rooms": [{"name": "Room 1", "capacity": 50}]}, headers=cell).status_code == 422  # nobody registered yet
    reg = acc["student (hosteller)"]
    c.post(f"/api/exams/{eid}/register", headers=stu)
    c.post(f"/api/exam-admin/{eid}/override", json={"registration_no": reg, "note": "medical condonation"}, headers=admin)
    assert c.post(f"/api/exam-cell/papers/{paper_id}/seating", json={"rooms": [{"name": "Room 1", "capacity": 50}]}, headers=stu).status_code == 403
    assert c.post(f"/api/exam-cell/papers/{paper_id}/seating", json={"rooms": [{"name": "", "capacity": 50}]}, headers=cell).status_code == 422
    made = c.post(f"/api/exam-cell/papers/{paper_id}/seating", json={"rooms": [{"name": "Room 1", "capacity": 50}, {"name": "Room 2", "capacity": 50}]}, headers=cell)
    assert made.status_code == 201, made.text
    plan = made.json()
    seated = [s["registration_no"] for r in plan["rooms"] for s in r["students"]]
    assert reg in seated and len(seated) == len(set(seated))
    mine = c.get("/api/me/seats", headers=stu).json()["items"]
    assert mine[0]["room"] == "Room 1" and mine[0]["seat"] >= 1
    ticket = c.get(f"/api/exams/{eid}/hall-ticket", headers=stu).json()
    assert ticket["papers"][0]["room"] == "Room 1"
    # regenerating replaces, never duplicates
    again = c.post(f"/api/exam-cell/papers/{paper_id}/seating", json={"rooms": [{"name": "Hall A", "capacity": 30}]}, headers=cell).json()
    assert [r["room"] for r in again["rooms"]] == ["Hall A"]
    # invigilators: automatic, fair, and nobody in two places at once
    auto = c.post(f"/api/exam-cell/papers/{paper_id}/duties/auto", json={"per_room": 2}, headers=cell)
    assert auto.status_code == 201, auto.text
    guards = auto.json()["rooms"][0]["invigilators"]
    assert len(guards) == 2 and guards[0]["staff_code"] != guards[1]["staff_code"]
    assert c.post(f"/api/exam-cell/papers/{paper_id}/duties", json={"room": "Hall A", "staff_code": guards[0]["staff_code"]}, headers=cell).status_code == 422  # already on duty
    assert c.post(f"/api/exam-cell/papers/{paper_id}/duties", json={"room": "Nowhere", "staff_code": acc["faculty"]}, headers=cell).status_code == 422
    assert c.get(f"/api/exam-cell/papers/{paper_id}/plan", headers=fac).status_code == 403


def test_electives_have_seats_one_per_group_and_a_closing_date(school):
    from app.models import Subject

    db, acc, c = school
    stu, admin, other = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["admin"]), sign_in(c, acc["student (club leader)"])
    me = _stu(db, acc["student (hosteller)"])
    subs = db.scalars(select(Subject).where(Subject.branch_id == me.branch_id).order_by(Subject.id).limit(3)).all()
    soon = (date.today() + timedelta(days=5)).isoformat()
    mk = lambda s, seats, group="Professional Elective I", closes=soon: c.post("/api/electives", json={"subject_id": s.id, "term": "2026-odd", "group_name": group, "seats": seats, "closes_on": closes}, headers=admin)  # noqa: E731
    assert c.post("/api/electives", json={"subject_id": subs[0].id, "term": "2026-odd", "group_name": "G", "seats": 1, "closes_on": soon}, headers=stu).status_code == 403
    a = mk(subs[0], 1)
    assert a.status_code == 201, a.text
    assert mk(subs[0], 1).status_code == 422  # already offered this term
    b = mk(subs[1], 5)
    assert b.status_code == 201
    listed = c.get("/api/electives", headers=stu).json()["items"]
    assert {x["code"] for x in listed} >= {subs[0].code, subs[1].code}
    assert c.post(f"/api/electives/{a.json()['id']}/enrol", headers=stu).status_code == 200
    assert c.post(f"/api/electives/{a.json()['id']}/enrol", headers=stu).status_code == 422  # already taken
    assert c.post(f"/api/electives/{b.json()['id']}/enrol", headers=stu).status_code == 422  # one per group
    # the single seat is gone for the next student of the same branch
    if other and _stu(db, acc["student (club leader)"]).branch_id == me.branch_id:
        full = c.post(f"/api/electives/{a.json()['id']}/enrol", headers=other)
        assert full.status_code == 422 and "full" in full.text
    assert c.post(f"/api/electives/{a.json()['id']}/drop", headers=stu).status_code == 200
    assert c.post(f"/api/electives/{b.json()['id']}/enrol", headers=stu).status_code == 200  # switched
    assert "registration_no" in c.get(f"/api/electives/{b.json()['id']}/roster.csv", headers=admin).text
    assert c.get(f"/api/electives/{b.json()['id']}/roster.csv", headers=stu).status_code == 403
    # a closed window cannot be changed
    from app.models import ElectiveOffering

    db.get(ElectiveOffering, b.json()["id"]).closes_on = date.today() - timedelta(days=1)
    db.flush()
    assert c.post(f"/api/electives/{b.json()['id']}/drop", headers=stu).status_code == 422


def test_staff_leave_balances_and_overlaps(school):
    db, acc, c = school
    fac, hr = sign_in(c, acc["faculty"]), sign_in(c, acc["hr officer"])
    y = date.today().year
    d = lambda n: date(y, 3, 1) + timedelta(days=n)  # noqa: E731
    ask = lambda t, a, b: c.post("/api/service/staff_leave", json={"answers": {"type": t, "from": d(a).isoformat(), "to": d(b).isoformat(), "reason": "Family"}}, headers=fac)  # noqa: E731
    assert ask("Casual", 5, 2).status_code == 422  # backwards
    assert ask("Casual", 0, 14).status_code == 422 and "12" in ask("Casual", 0, 14).text  # 15 days of a 12-day quota
    first = ask("Casual", 0, 3)
    assert first.status_code == 201, first.text
    assert ask("Casual", 3, 5).status_code == 422  # overlaps the first
    second = ask("Casual", 10, 14)  # a second open request is allowed (different days)
    assert second.status_code == 201, second.text
    bal = {r["type"]: r for r in c.get("/api/me/leave-balance", headers=fac).json()["items"]}
    assert bal["Casual"]["pending"] == 9 and bal["Casual"]["left"] == 3 and bal["Casual"]["taken"] == 0
    assert ask("Casual", 20, 23).status_code == 422  # only 3 left
    done = c.post(f"/api/service/{first.json()['id']}/act", json={"action": "complete"}, headers=hr)
    assert done.status_code == 200
    bal = {r["type"]: r for r in c.get("/api/me/leave-balance", headers=fac).json()["items"]}
    assert bal["Casual"]["taken"] == 4
    assert c.get(f"/api/hr/balance/{acc['faculty']}", headers=hr).json()["items"]
    assert c.get(f"/api/hr/balance/{acc['hr officer']}", headers=fac).status_code == 403  # nobody else's balance
    assert c.get("/api/hr/away", headers=fac).status_code == 403
    today = date.today()
    c.post("/api/service/staff_leave", json={"answers": {"type": "Duty", "from": today.isoformat(), "to": today.isoformat(), "reason": "Workshop"}}, headers=fac)
    rid = [x for x in c.get("/api/service", headers=fac).json()["items"] if x["status"] == "submitted"][0]["id"]
    assert c.post(f"/api/service/{rid}/act", json={"action": "complete"}, headers=hr).status_code == 200
    assert [x["staff_code"] for x in c.get("/api/hr/away", headers=hr).json()["items"]] == [acc["faculty"]]


def test_research_records_are_verified_by_someone_else(school):
    db, acc, c = school
    fac, cell, stu = sign_in(c, acc["faculty"]), sign_in(c, acc["research cell"]), sign_in(c, acc["student (hosteller)"])
    body = {"kind": "journal", "title": "Low-cost soil sensors", "venue": "IEEE Sensors", "year": 2026, "link": "https://example.org/p"}
    assert c.post("/api/research/publications", json=body, headers=stu).status_code == 403
    assert c.post("/api/research/publications", json={**body, "link": "javascript:alert(1)"}, headers=fac).status_code == 422
    assert c.post("/api/research/publications", json={**body, "kind": "poem"}, headers=fac).status_code == 422
    p = c.post("/api/research/publications", json=body, headers=fac)
    assert p.status_code == 201, p.text
    assert c.post("/api/research/publications", json=body, headers=fac).status_code == 422  # already recorded
    assert c.get("/api/research/publications", headers=fac).status_code == 403
    assert c.get("/api/research/report.csv", headers=cell).text.count("Low-cost") == 0  # not verified yet
    assert c.post(f"/api/research/publications/{p.json()['id']}/decide", json={"verify": False}, headers=cell).status_code == 422  # a reason is needed
    assert c.post(f"/api/research/publications/{p.json()['id']}/decide", json={"verify": True}, headers=cell).status_code == 200
    assert "Low-cost soil sensors" in c.get("/api/research/report.csv?year=2026", headers=cell).text
    assert c.get("/api/research/mine", headers=fac).json()["items"][0]["status"] == "verified"
    own = c.post("/api/research/publications", json={**body, "title": "Mine"}, headers=cell).json()
    assert c.post(f"/api/research/publications/{own['id']}/decide", json={"verify": True}, headers=cell).status_code == 403


def test_placement_rounds_move_students_through_and_the_placement_officer_can_post(school):
    db, acc, c = school
    po, stu = sign_in(c, acc["placement officer"]), sign_in(c, acc["student (hosteller)"])
    me = _stu(db, acc["student (hosteller)"])
    o = c.post("/api/opportunities", json={"kind": "placement", "company": "Wipro", "title": "Drive", "branch_codes": [me.branch.code], "min_year": 1, "deadline": (datetime.now(UTC) + timedelta(days=5)).isoformat()}, headers=po)
    assert o.status_code == 200, o.text
    oid = o.json()["id"]
    assert c.post(f"/api/opportunities/{oid}/apply", json={"note": "ready"}, headers=stu).status_code == 200
    assert c.post(f"/api/opportunities/{oid}/rounds", json={"name": "Aptitude"}, headers=stu).status_code == 403
    r1 = c.post(f"/api/opportunities/{oid}/rounds", json={"name": "Aptitude", "venue": "Lab 2"}, headers=po).json()
    r2 = c.post(f"/api/opportunities/{oid}/rounds", json={"name": "HR interview"}, headers=po).json()
    assert (r1["position"], r2["position"]) == (1, 2)
    reg = acc["student (hosteller)"]
    skip = c.post(f"/api/opportunities/{oid}/rounds/{r2['id']}/results", json={"cleared": [reg]}, headers=po)
    assert skip.status_code == 422 and "previous round" in skip.text  # cannot skip round 1
    assert c.post(f"/api/opportunities/{oid}/rounds/{r1['id']}/results", json={"cleared": [reg], "eliminated": [reg]}, headers=po).status_code == 422
    ok = c.post(f"/api/opportunities/{oid}/rounds/{r1['id']}/results", json={"cleared": [reg]}, headers=po)
    assert ok.status_code == 200 and ok.json()["recorded"] == 1
    mine = c.get(f"/api/opportunities/{oid}/rounds", headers=stu).json()["items"]
    assert [x["mine"] for x in mine] == ["cleared", None]
    apps = c.get(f"/api/opportunities/{oid}/applicants", headers=po).json()["items"]
    assert apps[0]["status"] == "shortlisted"
    assert c.post(f"/api/opportunities/{oid}/rounds/{r2['id']}/results", json={"cleared": [reg]}, headers=po).status_code == 200
    assert c.get(f"/api/opportunities/{oid}/applicants", headers=po).json()["items"][0]["status"] == "selected"
    assert c.get(f"/api/opportunities/{oid}/rounds", headers=sign_in(c, acc["student (club leader)"])).status_code in (403, 404)  # never applied


def test_activities_enrol_log_hours_and_complete(school):
    db, acc, c = school
    sa, stu, other = sign_in(c, acc["student affairs"]), sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["student (club leader)"])
    prog = {"name": "NSS Unit 1", "kind": "nss", "description": "Community service", "seats": 1, "hours_needed": 20}
    assert c.post("/api/activities", json=prog, headers=stu).status_code == 403
    p = c.post("/api/activities", json=prog, headers=sa)
    assert p.status_code == 201, p.text
    assert c.post("/api/activities", json=prog, headers=sa).status_code == 422
    pid = p.json()["id"]
    assert c.post(f"/api/activities/{pid}/enrol", headers=stu).status_code == 200
    assert c.post(f"/api/activities/{pid}/enrol", headers=stu).status_code == 422
    full = c.post(f"/api/activities/{pid}/enrol", headers=other)
    assert full.status_code == 422 and "full" in full.text
    reg = acc["student (hosteller)"]
    h = lambda n, day=None: c.post(f"/api/activities/{pid}/hours", json={"registration_no": reg, "day": (day or date.today()).isoformat(), "hours": n, "what": "Village cleanliness drive"}, headers=sa)  # noqa: E731
    assert h(13).status_code == 422  # a day is at most 12 hours
    assert h(5, date.today() + timedelta(days=2)).status_code == 422  # not in the future
    assert h(8).status_code == 201 and h(8).json()["total"] == 16
    assert c.post(f"/api/activities/{pid}/hours", json={"registration_no": acc["student (club leader)"], "day": date.today().isoformat(), "hours": 3, "what": "x"}, headers=sa).status_code == 422  # not enrolled
    mine = [x for x in c.get("/api/activities", headers=stu).json()["items"] if x["id"] == pid][0]
    assert mine["hours"] == 16 and mine["complete"] is False
    h(5)
    mine = [x for x in c.get("/api/activities", headers=stu).json()["items"] if x["id"] == pid][0]
    assert mine["complete"] is True
    assert c.get(f"/api/activities/{pid}/roster", headers=stu).status_code == 403
    assert c.get(f"/api/activities/{pid}/roster", headers=sa).json()["items"][0]["complete"] is True
    assert c.post(f"/api/activities/{pid}/withdraw", headers=stu).status_code == 200
    assert c.post(f"/api/activities/{pid}/enrol", headers=other).status_code == 200  # the seat is free again


def test_syllabus_is_edited_by_the_hod_and_read_by_the_branch(school):
    db, acc, c = school
    from app.models import Branch, Subject

    me = _stu(db, acc["student (hosteller)"])
    sub = db.scalar(select(Subject).where(Subject.branch_id == me.branch_id))
    stu, admin, fac = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["admin"]), sign_in(c, acc["faculty"])
    body = {"units": [{"title": "Limits", "topics": "epsilon-delta", "hours": 8}, {"title": "Series", "hours": 10}], "outcomes": [{"code": "co1", "text": "Test convergence"}, {"code": "CO2", "text": "Differentiate"}]}
    assert c.put(f"/api/subjects/{sub.id}/syllabus", json=body, headers=stu).status_code == 403
    assert c.put(f"/api/subjects/{sub.id}/syllabus", json=body, headers=fac).status_code == 403  # a teacher is not the HoD
    assert c.put(f"/api/subjects/{sub.id}/syllabus", json={"units": [{"title": "", "hours": 1}], "outcomes": []}, headers=admin).status_code == 422
    assert c.put(f"/api/subjects/{sub.id}/syllabus", json={"units": [], "outcomes": [{"code": "CO1", "text": "a"}, {"code": "CO1", "text": "b"}]}, headers=admin).status_code == 422
    ok = c.put(f"/api/subjects/{sub.id}/syllabus", json=body, headers=admin)
    assert ok.status_code == 200, ok.text
    seen = c.get(f"/api/subjects/{sub.id}/syllabus", headers=stu).json()
    assert [u["title"] for u in seen["units"]] == ["Limits", "Series"] and seen["outcomes"][0]["code"] == "CO1" and seen["can_edit"] is False
    other = db.scalar(select(Subject).where(Subject.branch_id != me.branch_id))
    if other:
        assert c.get(f"/api/subjects/{other.id}/syllabus", headers=stu).status_code in (403, 404)
    assert Branch  # keeps the import used


def test_appraisal_is_submitted_then_reviewed_by_someone_else(school):
    db, acc, c = school
    fac, admin, hr = sign_in(c, acc["faculty"]), sign_in(c, acc["admin"]), sign_in(c, acc["hr officer"])
    y = date.today().year
    assert c.get("/api/appraisal/mine", headers=sign_in(c, acc["student (hosteller)"])).status_code == 403
    short = c.put("/api/appraisal/mine", json={"year": y, "achievements": "short", "goals": "", "submit": True}, headers=fac)
    assert short.status_code == 422
    assert c.put("/api/appraisal/mine", json={"year": y, "achievements": "Taught four courses, ran a workshop, guided two projects.", "goals": "Publish one paper", "submit": False}, headers=fac).json()["status"] == "draft"
    sub = c.put("/api/appraisal/mine", json={"year": y, "achievements": "Taught four courses, ran a workshop, guided two projects.", "goals": "Publish one paper", "submit": True}, headers=fac)
    assert sub.json()["status"] == "submitted"
    assert c.put("/api/appraisal/mine", json={"year": y, "achievements": "Changed my mind about everything here", "goals": "x"}, headers=fac).status_code == 422  # locked
    assert c.get("/api/appraisal/waiting", headers=fac).status_code == 403
    items = c.get("/api/appraisal/waiting", headers=hr).json()["items"]
    assert [i["staff_code"] for i in items] == [acc["faculty"]]
    aid = items[0]["id"]
    assert c.post(f"/api/appraisal/{aid}/review", json={"rating": 9, "remark": "x"}, headers=hr).status_code == 422
    assert c.post(f"/api/appraisal/{aid}/review", json={"rating": 4, "remark": "Solid year"}, headers=hr).json()["status"] == "reviewed"
    assert c.get("/api/appraisal/mine", headers=fac).json()["rating"] == 4
    assert c.post(f"/api/appraisal/{aid}/review", json={"rating": 5, "remark": "again"}, headers=admin).status_code in (403, 404)


def test_public_enquiry_is_answered_by_the_admin_office(school):
    db, acc, c = school
    clerk, stu = sign_in(c, acc["clerk"]), sign_in(c, acc["student (hosteller)"])
    body = {"name": "Meera", "contact": "9876543210", "topic": "admission", "message": "What is the last date to apply for B.Tech?"}
    assert c.post("/api/enquiries", json={**body, "contact": "nope"}).status_code == 422
    assert c.post("/api/enquiries", json={**body, "topic": "gossip"}).status_code == 422
    assert c.post("/api/enquiries", json={**body, "message": "hi"}).status_code == 422
    ref = c.post("/api/enquiries", json=body)
    assert ref.status_code == 201, ref.text
    ref = ref.json()["reference"]
    assert c.get("/api/enquiries/status", params={"reference": ref, "contact": "9999999999"}).status_code == 422  # wrong contact reveals nothing
    assert c.get("/api/enquiries/status", params={"reference": ref, "contact": "9876543210"}).json()["status"] == "new"
    assert c.get("/api/enquiries", headers=stu).status_code == 403
    rows = c.get("/api/enquiries", headers=clerk).json()["items"]
    assert rows[0]["reference"] == ref
    assert c.post(f"/api/enquiries/{rows[0]['id']}/answer", json={"text": "Applications close on 30 June."}, headers=clerk).status_code == 200
    assert c.get("/api/enquiries/status", params={"reference": ref, "contact": "9876543210"}).json()["answer"].startswith("Applications close")
    assert c.get("/api/enquiries", headers=clerk).json()["items"] == []
    for _ in range(8):
        last = c.post("/api/enquiries", json=body)
    assert last.status_code == 429  # slowed down


def test_service_desk_bulk_actions_reapply_csv_and_grace_marks(school):
    db, acc, c = school
    cell, stu = sign_in(c, acc["exam cell"]), sign_in(c, acc["student (hosteller)"])
    g = c.post("/api/service/grace_marks", json={"answers": {"code": "XX1", "marks_short": 9}}, headers=stu)
    assert g.status_code == 422  # only 1 to 5 marks short
    g = c.post("/api/service/grace_marks", json={"answers": {"code": "NOPE", "marks_short": 2}}, headers=stu)
    assert g.status_code == 422  # not in the student's results
    r = c.post("/api/service/exam_query", json={"answers": {"question": "When are results out?"}}, headers=stu)
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert c.post(f"/api/service/{rid}/reapply", headers=stu).status_code == 422  # still open
    assert c.post("/api/sections/exams/bulk", json={"ids": [rid], "action": "reject"}, headers=stu).status_code == 403
    out = c.post("/api/sections/exams/bulk", json={"ids": [rid, 99999], "action": "reject"}, headers=cell).json()
    assert out["done"] == [] and len(out["failed"]) == 2  # a decline needs a reason; 99999 is unknown
    out = c.post("/api/sections/exams/bulk", json={"ids": [rid], "action": "reject", "note": "Ask again with the exam name"}, headers=cell).json()
    assert out["done"] == [rid]
    again = c.post(f"/api/service/{rid}/reapply", headers=stu)
    assert again.status_code == 201 and again.json()["id"] != rid
    csv = c.get("/api/sections/exams/queue.csv", headers=cell)
    assert csv.status_code == 200 and "SRV-" in csv.text and "When are results out?" in csv.text
    assert c.get("/api/sections/exams/queue.csv", headers=stu).status_code == 403
    assert c.get("/api/sections/placement/queue.csv", headers=cell).status_code == 403


def test_service_book_is_kept_by_hr_and_read_by_the_staff_member(school):
    db, acc, c = school
    hr, fac, stu = sign_in(c, acc["hr officer"]), sign_in(c, acc["faculty"]), sign_in(c, acc["student (hosteller)"])
    code = c.get("/api/me/service-book", headers=fac).json()["staff_code"]
    assert c.get("/api/me/service-book", headers=stu).status_code in (401, 403)
    body = {"kind": "promotion", "title": "Assistant to Associate Professor", "on": date.today().isoformat()}
    assert c.post(f"/api/hr/service-book/{code}", json=body, headers=fac).status_code == 403  # not even your own
    assert c.post(f"/api/hr/service-book/{code}", json={**body, "kind": "party"}, headers=hr).status_code == 422
    future = (date.today() + timedelta(days=3)).isoformat()
    assert c.post(f"/api/hr/service-book/{code}", json={**body, "on": future}, headers=hr).status_code == 422
    assert c.post(f"/api/hr/service-book/{code}", json=body, headers=hr).status_code == 201
    mine = c.get("/api/me/service-book", headers=fac).json()["entries"]
    assert [e["title"] for e in mine] == ["Assistant to Associate Professor"]
    assert c.get(f"/api/hr/service-book/{code}", headers=fac).status_code == 403
    assert len(c.get(f"/api/hr/service-book/{code}", headers=hr).json()["entries"]) == 1
    assert c.get("/api/hr/service-book/NOBODY", headers=hr).status_code in (404, 422)


def test_convocation_registration_needs_eligibility_and_closes(school):
    db, acc, c = school
    cell, stu = sign_in(c, acc["alumni cell"]), sign_in(c, acc["student (hosteller)"])
    held = date.today() + timedelta(days=30)
    body = {"title": "Convocation 2026", "held_on": held.isoformat(), "closes": (date.today() + timedelta(days=10)).isoformat(), "venue": "Main Auditorium", "max_guests": 2}
    assert c.post("/api/convocations", json=body, headers=stu).status_code == 403
    assert c.post("/api/convocations", json={**body, "closes": held.isoformat()}, headers=cell).status_code == 422
    cid = c.post("/api/convocations", json=body, headers=cell).json()["id"]
    assert c.post(f"/api/convocations/{cid}/register", json={"guests": 1}, headers=stu).status_code == 422  # not in the last year
    db.scalar(select(Student).where(Student.registration_no == acc["student (hosteller)"])).academic_status = "passed_out"
    db.flush()
    assert c.post(f"/api/convocations/{cid}/register", json={"guests": 4}, headers=stu).status_code == 422
    assert c.post(f"/api/convocations/{cid}/register", json={"guests": 1, "gown_size": "XXL"}, headers=stu).status_code == 422
    assert c.post(f"/api/convocations/{cid}/register", json={"guests": 1, "gown_size": "M"}, headers=stu).status_code == 200
    mine = c.get("/api/convocations", headers=stu).json()["items"][0]
    assert mine["mine"]["guests"] == 1 and mine["registered"] == 1
    assert c.get(f"/api/convocations/{cid}/report.csv", headers=stu).status_code == 403
    assert acc["student (hosteller)"] in c.get(f"/api/convocations/{cid}/report.csv", headers=cell).text
    assert c.post(f"/api/convocations/{cid}/withdraw", headers=stu).status_code == 200
    assert c.get("/api/convocations", headers=stu).json()["items"][0]["registered"] == 0
    # a ceremony whose registration has closed
    db.get(Convocation, cid).registration_closes = date.today() - timedelta(days=1)
    db.flush()
    assert c.post(f"/api/convocations/{cid}/register", json={"guests": 0}, headers=stu).status_code == 422


def test_students_hold_their_own_short_slot_on_a_ground(school):
    db, acc, c = school
    est, stu, fac = sign_in(c, acc["estates officer"]), sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["faculty"])
    gid = c.post("/api/venues", json={"name": "Football Ground", "kind": "ground", "capacity": 40}, headers=est).json()["id"]
    hid = c.post("/api/venues", json={"name": "Lecture Hall 9", "kind": "hall", "capacity": 40}, headers=est).json()["id"]
    start = (datetime.now(UTC) + timedelta(days=2)).replace(hour=16, minute=0, second=0, microsecond=0)
    body = {"venue_id": gid, "starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=1)).isoformat(), "purpose": "Practice", "attendees": 10}
    ok = c.post("/api/bookings", json=body, headers=stu)
    assert ok.status_code == 201 and ok.json()["status"] == "approved"  # no waiting when the slot is free
    assert c.post("/api/bookings", json=body, headers=fac).status_code == 422  # taken
    assert c.post("/api/bookings", json={**body, "venue_id": hid}, headers=stu).status_code == 422  # halls still go through a club
    long = {**body, "starts_at": (start + timedelta(days=1)).isoformat(), "ends_at": (start + timedelta(days=1, hours=3)).isoformat()}
    assert c.post("/api/bookings", json=long, headers=stu).status_code == 422
    for i in range(2, 5):
        r = c.post("/api/bookings", json={**body, "starts_at": (start + timedelta(days=i)).isoformat(), "ends_at": (start + timedelta(days=i, hours=1)).isoformat()}, headers=stu)
    assert r.status_code == 422  # the fourth upcoming slot is refused
    assert c.post(f"/api/bookings/{ok.json()['id']}/cancel", headers=stu).json()["status"] == "cancelled"


def test_staff_directory_shows_no_private_details(school):
    db, acc, c = school
    stu = sign_in(c, acc["student (hosteller)"])
    assert c.get("/api/directory").status_code == 401
    out = c.get("/api/directory", headers=stu).json()
    assert out["items"] and set(out["items"][0]) == {"name", "designation", "department", "email"}
    name = out["items"][0]["name"]
    hit = c.get("/api/directory", params={"q": name.split()[0].lower()}, headers=stu).json()["items"]
    assert any(i["name"] == name for i in hit)
    assert c.get("/api/directory", params={"q": "zzzznobody"}, headers=stu).json()["items"] == []


def test_payslips_are_entered_by_hr_and_private_to_the_person(school):
    db, acc, c = school
    hr, fac, stu = sign_in(c, acc["hr officer"]), sign_in(c, acc["faculty"]), sign_in(c, acc["student (hosteller)"])
    code = c.get("/api/me/service-book", headers=fac).json()["staff_code"]
    month = date.today().strftime("%Y-%m")
    body = {"month": month, "gross": 60000, "deductions": {"PF": 7200, "Tax": 3000}}
    assert c.post(f"/api/hr/payslips/{code}", json=body, headers=fac).status_code == 403
    assert c.post(f"/api/hr/payslips/{code}", json={**body, "month": "2999-01"}, headers=hr).status_code == 422
    assert c.post(f"/api/hr/payslips/{code}", json={**body, "deductions": {"PF": 70000}}, headers=hr).status_code == 422
    assert c.post(f"/api/hr/payslips/{code}", json={**body, "deductions": {"PF": -5}}, headers=hr).status_code == 422
    ok = c.post(f"/api/hr/payslips/{code}", json=body, headers=hr)
    assert ok.status_code == 201 and ok.json()["net"] == 49800
    assert c.post(f"/api/hr/payslips/{code}", json=body, headers=hr).status_code == 422  # one per month
    adm = sign_in(c, acc["admin"])
    fixed = c.post(f"/api/hr/payslips/{code}", json={**body, "gross": 61000}, headers=adm)
    assert fixed.status_code == 201 and fixed.json()["net"] == 50800  # only an admin corrects a month
    mine = c.get("/api/me/payslips", headers=fac).json()["items"]
    assert [p["net"] for p in mine] == [50800]
    assert c.get("/api/me/payslips", headers=hr).json()["items"] == []  # HR's own list is only their own
    assert c.get("/api/me/payslips", headers=stu).status_code in (401, 403)
    assert c.get("/api/hr/payslips.csv", params={"month": month}, headers=fac).status_code == 403
    assert code in c.get("/api/hr/payslips.csv", params={"month": month}, headers=hr).text


def test_counselling_notes_are_private_to_the_counsellor(school):
    db, acc, c = school
    cn, adm, stu = sign_in(c, acc["grievance"]), sign_in(c, acc["admin"]), sign_in(c, acc["student (hosteller)"])
    reg = acc["student (hosteller)"]
    body = {"registration_no": reg, "note": "Stressed about backlogs; plan a study schedule.", "follow_up_on": date.today().isoformat()}
    for h in (stu, adm):
        assert c.post("/api/counselling/notes", json=body, headers=h).status_code == 403  # even the admin
    assert c.post("/api/counselling/notes", json={**body, "follow_up_on": (date.today() - timedelta(days=1)).isoformat()}, headers=cn).status_code == 422
    n = c.post("/api/counselling/notes", json=body, headers=cn)
    assert n.status_code == 201, n.text
    for h in (stu, adm):
        assert c.get(f"/api/counselling/student/{reg}", headers=h).status_code == 403
        assert c.get("/api/counselling/due", headers=h).status_code == 403
    assert c.get(f"/api/counselling/student/{reg}", headers=cn).json()["items"][0]["note"].startswith("Stressed")
    due = c.get("/api/counselling/due", headers=cn).json()["items"]
    assert [d["id"] for d in due] == [n.json()["id"]]
    pending = db.execute(text("SELECT params::text FROM notification WHERE params::text LIKE '%Counselling follow-up%'")).scalars().all()
    assert pending and not any("backlogs" in p for p in pending)  # the student never gets the note
    assert c.post(f"/api/counselling/notes/{n.json()['id']}/done", headers=cn).json()["done"] is True
    assert c.get("/api/counselling/due", headers=cn).json()["items"] == []


def test_project_runs_from_proposal_to_marks(school):
    db, acc, c = school
    stu, fac, adm, clerk = (sign_in(c, acc[k]) for k in ("student (hosteller)", "faculty", "admin", "clerk"))
    body = {"title": "Smart water meter", "abstract": "A low-cost meter that reports daily use of water to the hostel office.", "guide_code": acc["faculty"]}
    assert c.get("/api/projects/guides", headers=fac).status_code == 403
    assert isinstance(c.get("/api/projects/guides", headers=stu).json()["items"], list)
    assert c.post("/api/projects", json={**body, "guide_code": acc["clerk"]}, headers=stu).status_code == 422  # not a teacher
    assert c.post("/api/projects", json={**body, "abstract": "too short"}, headers=stu).status_code == 422
    assert c.post("/api/projects", json=body, headers=fac).status_code == 403  # students only
    pid = c.post("/api/projects", json=body, headers=stu).json()["id"]
    assert c.post("/api/projects", json=body, headers=stu).status_code == 422  # one at a time
    assert c.get(f"/api/projects/{pid}", headers=clerk).status_code == 404  # outsiders see nothing
    assert [p["id"] for p in c.get("/api/projects/guiding", headers=fac).json()["items"]] == [pid]
    assert c.post(f"/api/projects/{pid}/submit", json={"link": "https://example.org/r.pdf"}, headers=stu).status_code == 422  # not approved yet
    assert c.post(f"/api/projects/{pid}/decide", json={"approve": True}, headers=stu).status_code in (403, 404)
    assert c.post(f"/api/projects/{pid}/decide", json={"approve": True}, headers=adm).status_code == 403  # only the guide
    assert c.post(f"/api/projects/{pid}/decide", json={"approve": True}, headers=fac).json()["status"] == "approved"
    assert c.post(f"/api/projects/{pid}/log", json={"text": "Sensor chosen and tested"}, headers=stu).status_code == 200
    assert c.post(f"/api/projects/{pid}/log", json={"text": "Add a battery estimate"}, headers=fac).json()["log"][-1]["by"] == "staff"
    assert c.post(f"/api/projects/{pid}/submit", json={"link": "ftp://x"}, headers=stu).status_code == 422
    assert c.post(f"/api/projects/{pid}/submit", json={"link": "https://example.org/r.pdf"}, headers=stu).json()["status"] == "submitted"
    assert c.post(f"/api/projects/{pid}/evaluate", json={"marks": 88}, headers=stu).status_code == 403
    assert c.post(f"/api/projects/{pid}/evaluate", json={"marks": 101}, headers=fac).status_code == 422
    done = c.post(f"/api/projects/{pid}/evaluate", json={"marks": 88}, headers=fac).json()
    assert done["status"] == "evaluated" and done["marks"] == 88
    assert c.get("/api/projects/mine", headers=stu).json()["items"][0]["marks"] == 88
    assert c.post("/api/projects", json=body, headers=stu).status_code == 201  # the next one may start


def test_support_plan_codes_are_shared_but_the_note_is_not(school):
    db, acc, c = school
    wel, stu, ex, adm, fac = (sign_in(c, acc[k]) for k in ("grievance", "student (hosteller)", "exam cell", "admin", "faculty"))
    reg = acc["student (hosteller)"]
    body = {"registration_no": reg, "needs": ["scribe", "extra_time"], "valid_until": (date.today() + timedelta(days=180)).isoformat(), "private_note": "Low vision, diagnosed 2024"}
    for h in (stu, ex, fac):
        assert c.post("/api/support/plans", json=body, headers=h).status_code == 403
    assert c.post("/api/support/plans", json={**body, "needs": ["magic"]}, headers=wel).status_code == 422
    assert c.post("/api/support/plans", json={**body, "valid_until": (date.today() - timedelta(days=1)).isoformat()}, headers=wel).status_code == 422
    assert c.post("/api/support/plans", json=body, headers=wel).status_code == 201
    mine = c.get("/api/support/mine", headers=stu).json()["plan"]
    assert mine["needs"] == ["extra_time", "scribe"] and "private_note" not in mine
    assert c.get("/api/support/plans", headers=wel).json()["items"][0]["private_note"].startswith("Low vision")
    seen = c.get("/api/support/plans", headers=ex).json()["items"][0]
    assert seen["needs"] == ["extra_time", "scribe"] and "private_note" not in seen  # the exam cell gets codes only
    assert c.get("/api/support/plans", headers=fac).status_code == 403
    assert c.post(f"/api/support/plans/{reg}/end", headers=ex).status_code == 403
    assert c.post(f"/api/support/plans/{reg}/end", headers=wel).status_code == 200
    assert c.get("/api/support/mine", headers=stu).json()["plan"] is None


def test_lab_slots_fill_up_clash_and_take_attendance(school):
    db, acc, c = school
    fac, stu, other, clerk = (sign_in(c, acc[k]) for k in ("faculty", "student (hosteller)", "student (club leader)", "clerk"))
    start = (datetime.now(UTC) + timedelta(days=3)).replace(hour=10, minute=0, second=0, microsecond=0)
    body = {"lab": "Networks Lab", "title": "Experiment 4: sockets", "starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=2)).isoformat(), "capacity": 1}
    assert c.post("/api/labs/slots", json=body, headers=stu).status_code == 403
    assert c.post("/api/labs/slots", json=body, headers=clerk).status_code == 403
    assert c.post("/api/labs/slots", json={**body, "ends_at": (start + timedelta(minutes=5)).isoformat()}, headers=fac).status_code == 422
    sid = c.post("/api/labs/slots", json=body, headers=fac).json()["id"]
    assert c.post("/api/labs/slots", json=body, headers=fac).status_code == 422  # same lab, same time
    assert c.post(f"/api/labs/slots/{sid}/signup", headers=stu).json()["left"] == 0
    assert c.post(f"/api/labs/slots/{sid}/signup", headers=stu).status_code == 422
    assert c.post(f"/api/labs/slots/{sid}/signup", headers=other).status_code == 422  # full
    assert [x["id"] for x in c.get("/api/labs/mine", headers=stu).json()["items"]] == [sid]
    assert c.get(f"/api/labs/slots/{sid}/roster", headers=stu).status_code == 403
    assert c.post(f"/api/labs/slots/{sid}/attendance", json={"present": []}, headers=fac).status_code == 422  # not started
    # a seat can be given back, and the next student takes it
    assert c.post(f"/api/labs/slots/{sid}/leave", headers=stu).json()["left"] == 1
    assert c.post(f"/api/labs/slots/{sid}/signup", headers=other).status_code == 200
    # the slot has started: attendance opens, signing up and leaving close
    slot = db.get(LabSlot, sid)
    slot.starts_at, slot.ends_at = datetime.now(UTC) - timedelta(minutes=30), datetime.now(UTC) + timedelta(hours=1)
    db.flush()
    reg = acc["student (club leader)"]
    assert c.post(f"/api/labs/slots/{sid}/leave", headers=other).status_code == 422
    assert c.post(f"/api/labs/slots/{sid}/attendance", json={"present": ["9999999999"]}, headers=fac).status_code == 422
    r = c.post(f"/api/labs/slots/{sid}/attendance", json={"present": [reg]}, headers=fac).json()
    assert r["students"][0]["attended"] is True


def test_admissions_pipeline_from_public_application_to_joining(school):
    db, acc, c = school
    clerk, stu = sign_in(c, acc["clerk"]), sign_in(c, acc["student (hosteller)"])
    br = c.get("/api/admissions/branches").json()
    assert br["items"], "the demo college has branches"
    code = br["items"][0]["code"]
    body = {"name": "Ritu Das", "contact": "9812345678", "branch": code, "entrance_rank": 4200, "category": "OBC"}
    assert c.post("/api/admissions/apply", json={**body, "branch": "ZZZ"}).status_code == 422
    assert c.post("/api/admissions/apply", json={**body, "category": "Royal"}).status_code == 422
    assert c.post("/api/admissions/apply", json={**body, "contact": "nope"}).status_code == 422
    ref = c.post("/api/admissions/apply", json=body).json()["reference"]
    assert c.post("/api/admissions/apply", json=body).status_code == 422  # one live application per branch
    assert c.get("/api/admissions/status", params={"reference": ref, "contact": "9000000000"}).status_code == 422
    assert c.get("/api/admissions/status", params={"reference": ref, "contact": "9812345678"}).json()["status"] == "applied"
    assert c.get("/api/admissions/pipeline", headers=stu).status_code == 403
    aid = c.get("/api/admissions/pipeline", headers=clerk).json()["items"][0]["id"]
    assert c.post(f"/api/admissions/{aid}/move", json={"to": "admitted"}, headers=clerk).status_code == 422  # cannot skip stages
    assert c.post(f"/api/admissions/{aid}/move", json={"to": "docs_ok"}, headers=stu).status_code == 403
    for step in ("docs_ok", "offered", "admitted"):
        assert c.post(f"/api/admissions/{aid}/move", json={"to": step}, headers=clerk).json()["status"] == step
    assert c.get("/api/admissions/status", params={"reference": ref, "contact": "9812345678"}).json()["status"] == "admitted"
    assert c.post("/api/admissions/withdraw", json={"reference": ref, "contact": "9812345678"}).status_code == 422  # too late
    assert c.get("/api/admissions/pipeline", headers=clerk).json()["counts"]["admitted"] == 1
    assert ref in c.get("/api/admissions/report.csv", headers=clerk).text
    other = c.post("/api/admissions/apply", json={**body, "contact": "9000011111"}).json()["reference"]
    assert c.post("/api/admissions/withdraw", json={"reference": other, "contact": "9000011111"}).json()["status"] == "withdrawn"
    oid = [x for x in c.get("/api/admissions/pipeline", headers=clerk).json()["items"] if x["reference"] == other][0]["id"]
    assert c.post(f"/api/admissions/{oid}/move", json={"to": "rejected"}, headers=clerk).status_code == 422  # withdrawn is final


def test_volunteer_certificate_needs_the_hours_and_verifies_publicly(school):
    db, acc, c = school
    sa, stu, other = sign_in(c, acc["student affairs"]), sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["student (club leader)"])
    pid = c.post("/api/activities", json={"name": "NCC Wing", "kind": "ncc", "description": "Drill", "seats": 5, "hours_needed": 10}, headers=sa).json()["id"]
    c.post(f"/api/activities/{pid}/enrol", headers=stu)
    reg = acc["student (hosteller)"]
    log = lambda n: c.post(f"/api/activities/{pid}/hours", json={"registration_no": reg, "day": date.today().isoformat(), "hours": n, "what": "Drill"}, headers=sa)  # noqa: E731
    log(6)
    assert c.get(f"/api/activities/{pid}/certificate", headers=stu).status_code == 422  # 6 of 10 hours
    log(5)
    cert = c.get(f"/api/activities/{pid}/certificate", headers=stu)
    assert cert.status_code == 200, cert.text
    doc = cert.json()
    assert doc["hours"] == 11 and doc["registration_no"] == reg
    assert c.get(f"/api/activities/{pid}/certificate", headers=other).status_code == 404  # not enrolled
    ok = c.get(f"/api/verify/{doc['verify_code']}").json()
    assert ok["valid"] is True and ok["hours"] == 11 and reg not in str(ok)  # the number is masked
    forged = doc["verify_code"].rsplit(".", 2)[0] + ".99." + doc["verify_code"].rsplit(".", 1)[1]
    assert c.get(f"/api/verify/{forged}").json()["valid"] is False


def test_incident_register_is_staff_only_and_high_severity_alerts_the_principal(school):
    db, acc, c = school
    guard, stu, adm, fac = (sign_in(c, acc[k]) for k in ("guard", "student (hosteller)", "admin", "faculty"))
    body = {"kind": "fight", "severity": "high", "place": "Main gate", "description": "Two groups of students clashed at the gate.", "registration_no": acc["student (hosteller)"]}
    for h in (stu, fac):
        assert c.post("/api/incidents", json=body, headers=h).status_code == 403
        assert c.get("/api/incidents", headers=h).status_code == 403
    assert c.post("/api/incidents", json={**body, "kind": "ghost"}, headers=guard).status_code == 422
    assert c.post("/api/incidents", json={**body, "description": "short"}, headers=guard).status_code == 422
    assert c.post("/api/incidents", json={**body, "registration_no": "0000000000"}, headers=guard).status_code == 422
    future = (datetime.now(UTC) + timedelta(hours=3)).isoformat()
    assert c.post("/api/incidents", json={**body, "occurred_at": future}, headers=guard).status_code == 422
    made = c.post("/api/incidents", json=body, headers=guard)
    assert made.status_code == 201, made.text
    iid = made.json()["id"]
    assert [i["id"] for i in c.get("/api/incidents", headers=guard).json()["items"]] == [iid]
    assert c.post(f"/api/incidents/{iid}/close", json={"note": "Spoken to both groups"}, headers=guard).status_code == 403  # a guard logs, a supervisor closes
    assert c.post(f"/api/incidents/{iid}/close", json={"note": "ok"}, headers=adm).status_code == 422
    assert c.post(f"/api/incidents/{iid}/close", json={"note": "Both groups counselled; parents informed"}, headers=adm).json()["status"] == "closed"
    assert c.post(f"/api/incidents/{iid}/close", json={"note": "Again, for good measure"}, headers=adm).status_code == 422
    assert c.get("/api/incidents", headers=guard).json()["items"] == []
    assert made.json()["reference"] in c.get("/api/incidents/report.csv", headers=adm).text
    assert c.get("/api/incidents/report.csv", headers=guard).status_code == 403


def test_upkeep_jobs_roll_their_due_date_forward(school):
    db, acc, c = school
    est, stu, fac = sign_in(c, acc["estates officer"]), sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["faculty"])
    body = {"name": "Fire extinguisher check", "location": "Block A", "interval_days": 180}
    for h in (stu, fac):
        assert c.post("/api/maintenance", json=body, headers=h).status_code == 403
        assert c.get("/api/maintenance", headers=h).status_code == 403
    assert c.post("/api/maintenance", json={**body, "interval_days": 3}, headers=est).status_code == 422
    assert c.post("/api/maintenance", json={**body, "first_due": (date.today() - timedelta(days=1)).isoformat()}, headers=est).status_code == 422
    tid = c.post("/api/maintenance", json={**body, "first_due": date.today().isoformat()}, headers=est).json()["id"]
    assert c.post("/api/maintenance", json=body, headers=est).status_code == 422  # same job, same place
    assert [t["id"] for t in c.get("/api/maintenance", params={"due_soon": True}, headers=est).json()["items"]] == [tid]
    assert c.post(f"/api/maintenance/{tid}/done", json={"done_on": (date.today() + timedelta(days=1)).isoformat()}, headers=est).status_code == 422
    r = c.post(f"/api/maintenance/{tid}/done", json={"note": "All 12 checked"}, headers=est).json()
    assert r["next_due"] == (date.today() + timedelta(days=180)).isoformat() and r["last_done"] == date.today().isoformat()
    assert c.get("/api/maintenance", params={"due_soon": True}, headers=est).json()["items"] == []
    assert c.get(f"/api/maintenance/{tid}/history", headers=est).json()["items"][0]["note"] == "All 12 checked"
    assert c.post(f"/api/maintenance/{tid}/retire", headers=est).json()["active"] is False
    assert c.get("/api/maintenance", headers=est).json()["items"] == []


def test_placement_offers_are_recorded_answered_and_summed_into_statistics(school):
    db, acc, c = school
    po, stu, other, fac = (sign_in(c, acc[k]) for k in ("placement officer", "student (hosteller)", "student (club leader)", "faculty"))
    me = _stu(db, acc["student (hosteller)"])
    oid = c.post("/api/opportunities", json={"kind": "placement", "company": "TCS", "title": "Campus drive", "branch_codes": [me.branch.code], "min_year": 1, "deadline": (datetime.now(UTC) + timedelta(days=5)).isoformat()}, headers=po).json()["id"]
    c.post(f"/api/opportunities/{oid}/apply", json={"note": "ready"}, headers=stu)
    reg = acc["student (hosteller)"]
    body = {"opportunity_id": oid, "registration_no": reg, "role": "Systems Engineer", "ctc": 450000}
    assert c.post("/api/offers", json=body, headers=po).status_code == 422  # not selected yet
    c.post(f"/api/opportunities/{oid}/decide", json={"registration_no": reg, "status": "selected"}, headers=po)
    assert c.post("/api/offers", json=body, headers=stu).status_code == 403
    assert c.post("/api/offers", json=body, headers=fac).status_code == 403
    assert c.post("/api/offers", json={**body, "ctc": 5000}, headers=po).status_code == 422
    made = c.post("/api/offers", json=body, headers=po)
    assert made.status_code == 201, made.text
    assert c.post("/api/offers", json=body, headers=po).status_code == 422  # one offer per student per drive
    assert c.get("/api/offers/stats", headers=po).json()["overall"]["placed"] == 0  # not accepted yet
    oi = made.json()["id"]
    assert c.post(f"/api/offers/{oi}/answer", json={"accept": True}, headers=other).status_code == 404  # not yours
    assert c.get("/api/offers/mine", headers=stu).json()["items"][0]["lpa"] == 4.5
    assert c.post(f"/api/offers/{oi}/answer", json={"accept": True}, headers=stu).json()["status"] == "accepted"
    assert c.post(f"/api/offers/{oi}/answer", json={"accept": False}, headers=stu).status_code == 422  # final
    st = c.get("/api/offers/stats", headers=po).json()
    assert st["overall"] == {"placed": 1, "offers": 1, "highest": 4.5, "average": 4.5, "median": 4.5}
    assert st["branches"][me.branch.code]["placed"] == 1
    assert reg in c.get("/api/offers/report.csv", headers=po).text
    assert c.get("/api/offers/stats", headers=stu).status_code == 403


def test_placement_profile_is_the_students_own_and_reaches_the_cell_with_applicants(school):
    db, acc, c = school
    po, stu, fac = sign_in(c, acc["placement officer"]), sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["faculty"])
    me = _stu(db, acc["student (hosteller)"])
    assert c.get("/api/placement/profile", headers=fac).status_code == 403
    assert c.put("/api/placement/profile", json={"skills": ["Python"], "github": "not a link"}, headers=stu).status_code == 422
    assert c.put("/api/placement/profile", json={"skills": [f"s{i}" for i in range(13)]}, headers=stu).status_code == 422
    ok = c.put("/api/placement/profile", json={"skills": ["Python", "python", "SQL"], "summary": "Final year, likes data.", "github": "https://github.com/ritu"}, headers=stu)
    assert ok.status_code == 200 and ok.json()["skills"] == ["Python", "SQL"]  # no duplicates
    oid = c.post("/api/opportunities", json={"kind": "placement", "company": "Infosys", "title": "Drive", "branch_codes": [me.branch.code], "min_year": 1, "deadline": (datetime.now(UTC) + timedelta(days=5)).isoformat()}, headers=po).json()["id"]
    c.post(f"/api/opportunities/{oid}/apply", json={"note": "keen"}, headers=stu)
    row = c.get(f"/api/opportunities/{oid}/applicants", headers=po).json()["items"][0]
    assert row["skills"] == ["Python", "SQL"] and row["github"].endswith("/ritu")


def test_principals_overview_counts_what_is_waiting_and_is_leadership_only(school):
    db, acc, c = school
    adm, guard, stu, fac = (sign_in(c, acc[k]) for k in ("admin", "guard", "student (hosteller)", "faculty"))
    for h in (stu, fac, guard):
        assert c.get("/api/overview", headers=h).status_code == 403
    assert not any(x["key"] == "incidents" for x in c.get("/api/overview", headers=adm).json()["cards"])
    c.post("/api/incidents", json={"kind": "fire", "severity": "high", "place": "Lab 3", "description": "A small fire in the chemistry store room."}, headers=guard)
    cards = {x["key"]: x for x in c.get("/api/overview", headers=adm).json()["cards"]}
    assert cards["incidents"]["count"] >= 1 and cards["incidents_high"]["count"] >= 1
    assert cards["incidents"]["to"] == "/staff/incidents"
    assert "Lab 3" not in str(cards)  # counts only, never details


def test_cover_is_offered_only_for_teachers_on_leave_and_never_double_books(school):
    db, acc, c = school
    adm, stu, fac = (sign_in(c, acc[k]) for k in ("admin", "student (hosteller)", "faculty"))
    owner = db.scalar(select(Staff).where(Staff.staff_code == acc["faculty"]))
    slot, t = db.execute(select(TimetableSlot, Teaching).join(Teaching, Teaching.id == TimetableSlot.teaching_id).where(Teaching.faculty_staff_id == owner.id)).first()
    day = next(date.today() + timedelta(days=i) for i in range(1, 8) if (date.today() + timedelta(days=i)).weekday() == slot.weekday)
    q = {"day": day.isoformat()}
    for h in (stu, fac):
        assert c.get("/api/cover/needed", params=q, headers=h).status_code == 403
    assert c.get("/api/cover/needed", params=q, headers=adm).json()["items"] == []  # nobody is away
    db.add(ServiceRequest(reference="SR-TESTLEAVE", staff_id=owner.id, section="hr", type="staff_leave", answers={"type": "Casual", "from": day.isoformat(), "to": day.isoformat()}, status="completed"))
    db.flush()
    need = c.get("/api/cover/needed", params=q, headers=adm).json()["items"]
    row = next(n for n in need if n["teaching_id"] == t.id and n["period"] == slot.period)
    assert row["substitute"] is None
    free = c.get("/api/cover/free", params={**q, "period": slot.period}, headers=adm).json()["items"]
    codes = [f["staff_code"] for f in free]
    assert acc["faculty"] not in codes  # the teacher on leave is not offered
    codes = [x for x in codes if x in acc.values()] or codes  # prefer someone with a login in this test
    body = {"teaching_id": t.id, "day": day.isoformat(), "period": slot.period, "substitute_code": codes[0]}
    assert c.post("/api/cover", json=body, headers=fac).status_code == 403
    assert c.post("/api/cover", json={**body, "substitute_code": acc["faculty"]}, headers=adm).status_code == 422
    assert c.post("/api/cover", json={**body, "period": 10 if slot.period != 10 else 9}, headers=adm).status_code == 422  # no class then
    made = c.post("/api/cover", json=body, headers=adm)
    assert made.status_code == 201, made.text
    assert c.post("/api/cover", json=body, headers=adm).status_code == 422  # already covered
    need = c.get("/api/cover/needed", params=q, headers=adm).json()["items"]
    assert next(n for n in need if n["teaching_id"] == t.id and n["period"] == slot.period)["substitute"] == made.json()["substitute"]
    assert codes[0] in acc.values(), "the demo college has another teacher with a login"
    sub = sign_in(c, codes[0])
    mine = [x for d in c.get("/api/timetable", params={"start": day.isoformat()}, headers=sub).json()["days"] for x in d["classes"] if x["substitute"]]
    assert mine and mine[0]["covering_for"] == owner.full_name
    assert c.post(f"/api/cover/{made.json()['id']}/remove", headers=adm).status_code == 200


def test_grace_marks_enough_to_pass_clear_the_backlog_but_too_few_do_not(school):
    from tests.test_sections import _results

    db, acc, c = school
    me = _stu(db, acc["student (hosteller)"])
    _results(db, me, {0: 12})
    stu, cell = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["exam cell"])
    code = c.get("/api/exam-section", headers=stu).json()["backlogs"][0]["code"]
    ask = lambda n: c.post("/api/service/grace_marks", json={"answers": {"code": code, "marks_short": n}}, headers=stu).json()  # noqa: E731
    first = ask(2)
    done = lambda rid, note: c.post(f"/api/service/{rid}/act", json={"action": "complete", "note": note}, headers=cell)  # noqa: E731
    assert done(first["id"], "no number here").status_code == 422
    assert done(first["id"], "9 marks awarded").status_code == 422  # beyond the 5 mark limit
    assert done(first["id"], "1 mark awarded").status_code == 200
    assert code in [b["code"] for b in c.get("/api/exam-section", headers=stu).json()["backlogs"]]  # still short by one
    second = ask(2)
    assert done(second["id"], "2 marks awarded under the moderation rule").status_code == 200
    assert code not in [b["code"] for b in c.get("/api/exam-section", headers=stu).json()["backlogs"]]


def test_fee_extension_moves_the_due_date_once(school):
    db, acc, c = school
    from app.models import FeeHead, StudentDue

    me = _stu(db, acc["student (hosteller)"])
    head = FeeHead(code="EXTX", name="Library deposit")
    db.add(head)
    db.flush()
    db.add(StudentDue(student_id=me.id, fee_head_id=head.id, academic_year="2026-27", amount_due=500, amount_paid=0, due_date=date.today() + timedelta(days=3)))
    db.flush()
    stu, acct = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["accounts"])
    due = next(d for d in c.get("/api/dues", headers=stu).json()["items"] if d["balance"] > 0)
    ask = lambda **kw: c.post("/api/service/fee_extension", json={"answers": {"head": due["head"], "days": 10, "reason": "Waiting for the scholarship money", **kw}}, headers=stu)  # noqa: E731
    assert ask(days=45).status_code == 422
    assert ask(head="Moon tax").status_code == 422
    r = ask()
    assert r.status_code == 201, r.text
    done = c.post(f"/api/service/{r.json()['id']}/act", json={"action": "complete", "note": "Approved"}, headers=acct)
    assert done.status_code == 200, done.text
    after = next(d for d in c.get("/api/dues", headers=stu).json()["items"] if d["head"] == due["head"])
    assert after["due_date"] > due["due_date"]
    assert ask().status_code == 422  # once per due


def test_a_lent_role_works_only_inside_its_window_and_cannot_be_passed_on(school):
    db, acc, c = school
    clerk_staff = db.scalar(select(Staff).where(Staff.staff_code == acc["clerk"]))
    role = StaffRole(staff_id=clerk_staff.id, role="estates")
    db.add(role)
    db.flush()
    boss, fac, stu, adm = (sign_in(c, acc[k]) for k in ("clerk", "faculty", "student (hosteller)", "admin"))
    assert c.get("/api/maintenance", headers=fac).status_code == 403  # a teacher has no say over upkeep
    today = date.today()
    body = {"role_id": role.id, "to_code": acc["faculty"], "ends_on": (today + timedelta(days=5)).isoformat()}
    assert c.post("/api/delegations", json=body, headers=fac).status_code == 403  # not their role to lend
    assert c.post("/api/delegations", json={**body, "ends_on": (today + timedelta(days=40)).isoformat()}, headers=boss).status_code == 422
    assert c.post("/api/delegations", json={**body, "to_code": acc["clerk"]}, headers=boss).status_code == 422  # to oneself
    assert c.post("/api/delegations", json={**body, "starts_on": (today - timedelta(days=1)).isoformat()}, headers=boss).status_code == 422
    lent = c.post("/api/delegations", json=body, headers=boss)
    assert lent.status_code == 201, lent.text
    assert c.post("/api/delegations", json=body, headers=boss).status_code == 422  # already lent for those days
    assert c.get("/api/maintenance", headers=fac).status_code == 200  # the colleague now acts as estates
    assert "estates" not in [r["role"] for r in c.get("/api/delegations", headers=fac).json()["lendable"]]  # and cannot pass it on
    assert [d["role"] for d in c.get("/api/delegations", headers=fac).json()["received"]] == ["estates"]
    assert c.get("/api/delegations/live", headers=fac).status_code == 403
    assert len(c.get("/api/delegations/live", headers=adm).json()["items"]) == 1
    assert c.post(f"/api/delegations/{lent.json()['id']}/revoke", headers=stu).status_code == 403
    assert c.post(f"/api/delegations/{lent.json()['id']}/revoke", headers=fac).status_code == 200  # the receiver can give it back
    assert c.get("/api/maintenance", headers=fac).status_code == 403
    # sensitive roles are never lent
    adm_staff = db.scalar(select(Staff).where(Staff.staff_code == acc["admin"]))
    admin_role = db.scalar(select(StaffRole).where(StaffRole.staff_id == adm_staff.id, StaffRole.role == "admin"))
    assert c.post("/api/delegations", json={**body, "role_id": admin_role.id}, headers=adm).status_code == 422


def test_staff_today_is_for_staff_only(school):
    db, acc, c = school
    fac, stu = sign_in(c, acc["faculty"]), sign_in(c, acc["student (hosteller)"])
    r = c.get("/api/staff-today", headers=fac)
    assert r.status_code == 200, r.text
    assert {"classes", "duties", "labs", "loans_received"} <= set(r.json())
    assert c.get("/api/staff-today", headers=stu).status_code == 403
    assert c.get("/api/staff-today").status_code == 401


def test_reading_room_seats_fill_up_and_never_double_book(school):
    from datetime import UTC, datetime

    db, acc, c = school
    lib, stu, day, fac = (sign_in(c, acc[k]) for k in ("librarian", "student (hosteller)", "student (day scholar)", "faculty"))
    assert c.post("/api/reading/rooms", json={"name": "Main hall", "seats": 1}, headers=stu).status_code == 403
    assert c.post("/api/reading/rooms", json={"name": "Main hall", "seats": 0}, headers=lib).status_code == 422
    room = c.post("/api/reading/rooms", json={"name": "Main hall", "seats": 1}, headers=lib)
    assert room.status_code == 201, room.text
    rid, now = room.json()["id"], datetime.now(UTC).isoformat()
    body = {"room_id": rid, "starts_at": now, "hours": 2}
    assert c.post("/api/reading/book", json=body, headers=fac).status_code == 403
    assert c.post("/api/reading/book", json={**body, "hours": 9}, headers=stu).status_code == 422
    first = c.post("/api/reading/book", json=body, headers=stu)
    assert first.status_code == 201, first.text
    assert c.post("/api/reading/book", json=body, headers=stu).status_code == 422  # overlapping own seat
    assert c.post("/api/reading/book", json=body, headers=day).status_code == 422  # room full
    assert c.get("/api/reading/rooms", headers=day).json()["items"][0]["free"] == 0
    assert c.post(f"/api/reading/{first.json()['id']}/cancel", headers=day).status_code == 404  # not theirs
    assert c.post(f"/api/reading/{first.json()['id']}/cancel", headers=stu).status_code == 200
    assert c.post("/api/reading/book", json=body, headers=day).status_code == 201


def test_newly_added_request_types_reach_only_their_own_section(school):
    db, acc, c = school
    stu = sign_in(c, acc["student (hosteller)"])
    cases = {  # type -> (answers, role that handles it, role that must not see it)
        "income_caste_verification": ({"kind": "Income", "certificate_no": "INC-1", "issued_by": "Tahasil, Khordha"}, "clerk", "warden"),
        "readmission": ({"what": "Readmission after a break", "semester": 3, "reason": "Illness last year"}, "clerk", "warden"),
        "address_guardian_update": ({"guardian_name": "R Das", "guardian_phone": "9876543210", "relation": "Uncle", "address": "Unit 4, Bhubaneswar"}, "clerk", "warden"),
        "club_budget": ({"club": "Robotics", "what": "Event budget", "amount": 5000, "details": "Prize money"}, "student affairs", "clerk"),
        "contractor_pass": ({"company": "Sai Electricals", "people": 3, "work": "Wiring", "from": date.today().isoformat(), "to": (date.today() + timedelta(days=3)).isoformat()}, "guard", "clerk"),
        "discipline_appeal": ({"action": "Fine of Rs 500", "why": "I was not present"}, "grievance", "clerk"),
    }
    for kind, (answers, ok_role, no_role) in cases.items():
        r = c.post(f"/api/service/{kind}", json={"answers": answers}, headers=stu)
        assert r.status_code == 201, (kind, r.text)
        rid = r.json()["id"]
        yes, no = sign_in(c, acc[ok_role]), sign_in(c, acc[no_role])
        done = c.post(f"/api/service/{rid}/act", json={"action": "complete", "note": "Checked and recorded"}, headers=yes)
        assert done.status_code == 200, (kind, done.text)
        assert c.post(f"/api/service/{rid}/act", json={"action": "complete", "note": "x" * 5}, headers=no).status_code in (403, 404), kind


def test_duplicate_student_check_is_for_tech_admins_and_finds_shared_mobiles(school):
    db, acc, c = school
    a, b = _stu(db, acc["student (hosteller)"]), _stu(db, acc["student (day scholar)"])
    b.mobile = a.mobile
    db.flush()
    tech, clerk, stu = sign_in(c, acc["tech admin"]), sign_in(c, acc["clerk"]), sign_in(c, acc["student (hosteller)"])
    assert c.get("/api/admin/duplicate-students", headers=clerk).status_code == 403
    assert c.get("/api/admin/duplicate-students", headers=stu).status_code == 403
    found = c.get("/api/admin/duplicate-students", headers=tech)
    assert found.status_code == 200, found.text
    assert any(g["mobile"] == a.mobile and len(g["students"]) >= 2 for g in found.json()["shared_mobile"])


def test_staff_two_factor_login_codes_cannot_be_replayed_and_powerful_roles_must_enrol(school, monkeypatch):
    import time

    from app.config import settings
    from app.security import totp

    db, acc, c = school
    login_id = acc["clerk"]
    hdr = sign_in(c, login_id)
    started = c.post("/api/auth/me/2fa/start", headers=hdr)
    assert started.status_code == 200, started.text
    secret = started.json()["secret"]
    assert c.post("/api/auth/me/2fa/confirm", json={"code": "000000"}, headers=hdr).status_code == 422
    step = int(time.time() // 30)
    good = totp._code(secret, step)
    assert c.post("/api/auth/me/2fa/confirm", json={"code": good}, headers=hdr).status_code == 200
    # the password alone is no longer enough
    r = c.post("/api/auth/login", json={"identifier": login_id, "password": "demo-pass-2026"})
    assert r.status_code == 401 and r.headers.get("X-Two-Factor") == "required"
    assert c.post("/api/auth/login", json={"identifier": login_id, "password": "demo-pass-2026", "code": "123456"}).status_code == 401
    # the code already used to confirm cannot be reused; the next step's code works once
    assert c.post("/api/auth/login", json={"identifier": login_id, "password": "demo-pass-2026", "code": good}).status_code == 401
    nxt = totp._code(secret, step + 1)
    ok = c.post("/api/auth/login", json={"identifier": login_id, "password": "demo-pass-2026", "code": nxt})
    assert ok.status_code == 200, ok.text
    assert c.post("/api/auth/login", json={"identifier": login_id, "password": "demo-pass-2026", "code": nxt}).status_code == 401
    # a student has no two-factor
    assert c.get("/api/auth/me/2fa", headers=sign_in(c, acc["student (hosteller)"])).status_code == 403


def test_with_enforcement_on_a_powerful_role_is_blocked_until_it_enrols(school, monkeypatch):
    from app.config import settings

    db, acc, c = school
    monkeypatch.setattr(settings, "require_staff_2fa", True)
    hdr = sign_in(c, acc["accounts"])
    assert c.get("/api/staff-today", headers=hdr).status_code == 403  # enrol first
    assert c.get("/api/auth/me/2fa", headers=hdr).json()["required"] is True
    assert c.post("/api/auth/me/2fa/start", headers=hdr).status_code == 200
    # ordinary staff are not forced
    assert c.get("/api/staff-today", headers=sign_in(c, acc["faculty"])).status_code == 200


def test_discipline_fine_appeal_and_the_local_guardian(school):
    db, acc, c = school
    stu, other, ward, prin, clerk = (sign_in(c, acc[k]) for k in ("student (hosteller)", "student (day scholar)", "warden", "admin", "clerk"))
    reg = acc["student (hosteller)"]
    body = {"registration_no": reg, "kind": "fine", "reason": "Noise after lights out", "fine_amount": 200}
    assert c.post("/api/discipline", json=body, headers=stu).status_code == 403
    assert c.post("/api/discipline", json=body, headers=clerk).status_code == 403
    assert c.post("/api/discipline", json={**body, "fine_amount": 0}, headers=ward).status_code == 422
    made = c.post("/api/discipline", json=body, headers=ward)
    assert made.status_code == 201, made.text
    did = made.json()["id"]
    assert [x["id"] for x in c.get("/api/discipline/mine", headers=stu).json()["items"]] == [did]
    assert c.get("/api/discipline/mine", headers=other).json()["items"] == []  # private to the student
    assert any(ch["kind"] == "fine" and ch["amount"] == 200 for ch in c.get("/api/charges", headers=stu).json()["items"])
    assert c.get(f"/api/discipline/student/{reg}", headers=clerk).status_code == 403
    assert c.post(f"/api/discipline/{did}/appeal", json={"why": "short"}, headers=stu).status_code == 422
    assert c.post(f"/api/discipline/{did}/appeal", json={"why": "I was not in the hostel that night"}, headers=other).status_code == 404
    assert c.post(f"/api/discipline/{did}/appeal", json={"why": "I was not in the hostel that night"}, headers=stu).status_code == 200
    assert c.get("/api/discipline/appeals", headers=ward).status_code == 403  # a warden never decides appeals
    own = c.post("/api/discipline", json={**body, "kind": "warning", "fine_amount": 0, "reason": "Recorded by the same admin"}, headers=prin).json()["id"]
    assert c.post(f"/api/discipline/{own}/appeal", json={"why": "I did nothing of the sort"}, headers=stu).status_code == 200
    assert c.post(f"/api/discipline/{own}/decide", json={"outcome": "revoke", "note": "my own record"}, headers=prin).status_code == 403  # not by the recorder
    assert all(a["id"] != own for a in c.get("/api/discipline/appeals", headers=prin).json()["items"])
    assert len(c.get("/api/discipline/appeals", headers=prin).json()["items"]) == 1
    assert c.post(f"/api/discipline/{did}/decide", json={"outcome": "revoke", "note": "Gate log proves it"}, headers=prin).status_code == 200
    assert not any(ch["kind"] == "fine" and ch["status"] == "awaiting" for ch in c.get("/api/charges", headers=stu).json()["items"])

    g = {"full_name": "R Das", "mobile": "98765 43210", "relation": "Uncle", "address": "Unit 4, Bhubaneswar"}
    assert c.put("/api/me/local-guardian", json={**g, "mobile": "123"}, headers=stu).status_code == 422
    assert c.put("/api/me/local-guardian", json=g, headers=stu).status_code == 200
    assert c.get(f"/api/students/{reg}/local-guardian", headers=clerk).status_code == 403
    assert c.get(f"/api/students/{reg}/local-guardian", headers=ward).json()["guardian"]["mobile"] == "9876543210"


def test_tenders_need_two_quotes_stay_in_budget_and_are_awarded_by_the_right_roles(school):
    from app.models import Department

    db, acc, c = school
    stores, acct, fac, adm = (sign_in(c, acc[k]) for k in ("stores officer", "accounts", "faculty", "admin"))
    code = db.scalars(select(Department)).first().code
    year = c.get(f"/api/procurement/budgets/{code}", headers=stores).json()["year"]
    assert c.get("/api/procurement/vendors", headers=fac).status_code == 403
    assert c.post("/api/procurement/budgets", json={"department": code, "year": year, "amount": 100000}, headers=stores).status_code == 403
    assert c.post("/api/procurement/budgets", json={"department": code, "year": year, "amount": 100000}, headers=acct).status_code == 200
    v1 = c.post("/api/procurement/vendors", json={"name": "Sai Traders", "contact": "9000000001"}, headers=stores).json()["id"]
    v2 = c.post("/api/procurement/vendors", json={"name": "Odisha Supplies", "contact": "9000000002"}, headers=stores).json()["id"]
    assert c.post("/api/procurement/vendors", json={"name": "sai traders", "contact": "x"}, headers=stores).status_code == 422
    t = c.post("/api/procurement/tenders", json={"title": "Lab computers", "department": code, "estimate": 60000, "closes_on": (date.today() + timedelta(days=7)).isoformat()}, headers=stores)
    assert t.status_code == 201, t.text
    tid = t.json()["id"]
    q1 = c.post(f"/api/procurement/tenders/{tid}/quotes", json={"vendor_id": v1, "amount": 58000}, headers=stores).json()["quotes"][0]["id"]
    assert c.post(f"/api/procurement/tenders/{tid}/quotes", json={"vendor_id": v1, "amount": 50000}, headers=stores).status_code == 422  # one quote per vendor
    assert c.post(f"/api/procurement/tenders/{tid}/award", json={"quote_id": q1}, headers=acct).status_code == 422  # only one quote
    assert c.post(f"/api/procurement/tenders/{tid}/award", json={"quote_id": q1}, headers=stores).status_code == 403  # buyers do not award
    quotes = c.post(f"/api/procurement/tenders/{tid}/quotes", json={"vendor_id": v2, "amount": 54000}, headers=stores).json()["quotes"]
    dearer, cheaper = quotes[1]["id"], quotes[0]["id"]
    assert c.post(f"/api/procurement/tenders/{tid}/award", json={"quote_id": dearer}, headers=acct).status_code == 422  # dearer needs a reason
    done = c.post(f"/api/procurement/tenders/{tid}/award", json={"quote_id": cheaper}, headers=acct)
    assert done.status_code == 200 and done.json()["status"] == "awarded", done.text
    assert c.get(f"/api/procurement/budgets/{code}", headers=acct).json()["left"] == 46000
    # a direct purchase over Rs 25,000 must be a tender, and nothing may overspend the budget
    assert c.post("/api/procurement/spend", json={"department": code, "amount": 30000, "description": "Printer lot"}, headers=stores).status_code == 422
    assert c.post("/api/procurement/spend", json={"department": code, "amount": 20000, "description": "Chairs for lab"}, headers=stores).status_code == 201
    big = c.post("/api/procurement/tenders", json={"title": "Big job", "department": code, "estimate": 24000, "closes_on": (date.today() + timedelta(days=7)).isoformat()}, headers=stores).json()["id"]
    qb = c.post(f"/api/procurement/tenders/{big}/quotes", json={"vendor_id": v1, "amount": 24000}, headers=stores).json()["quotes"][0]["id"]
    assert c.post(f"/api/procurement/tenders/{big}/award", json={"quote_id": qb}, headers=adm).status_code == 200
    over = c.post("/api/procurement/spend", json={"department": code, "amount": 5000, "description": "More chairs"}, headers=stores)
    assert over.status_code == 422  # only Rs 2,000 left

    # the order: receive, then pay against a matching invoice, by a different person
    orders = c.get("/api/procurement/orders", headers=stores).json()["items"]
    po = next(o for o in orders if o["title"] == "Lab computers")
    assert po["status"] == "ordered" and po["amount"] == 54000
    assert c.post(f"/api/procurement/orders/{po['id']}/pay", json={"invoice_no": "INV-9", "invoice_amount": 54000, "reference": "UTR12345"}, headers=acct).status_code == 422  # not received yet
    assert c.post(f"/api/procurement/orders/{po['id']}/receive", json={"note": "10 PCs, boxes sealed"}, headers=fac).status_code == 403
    assert c.post(f"/api/procurement/orders/{po['id']}/receive", json={"note": "10 PCs, boxes sealed"}, headers=stores).status_code == 200
    assert c.post(f"/api/procurement/orders/{po['id']}/pay", json={"invoice_no": "INV-9", "invoice_amount": 50000, "reference": "UTR12345"}, headers=acct).status_code == 422  # invoice mismatch
    assert c.post(f"/api/procurement/orders/{po['id']}/pay", json={"invoice_no": "INV-9", "invoice_amount": 54000, "reference": "UTR12345"}, headers=stores).status_code == 403  # buyers do not pay
    paid = c.post(f"/api/procurement/orders/{po['id']}/pay", json={"invoice_no": "INV-9", "invoice_amount": 54000, "reference": "UTR12345"}, headers=acct)
    assert paid.status_code == 200 and paid.json()["status"] == "paid", paid.text
    # an order that has not arrived can be cancelled and the budget comes back
    po2 = next(o for o in c.get("/api/procurement/orders", headers=stores).json()["items"] if o["title"] == "Big job")
    before = c.get(f"/api/procurement/budgets/{code}", headers=acct).json()["left"]
    assert c.post(f"/api/procurement/orders/{po2['id']}/cancel", headers=acct).status_code == 200
    assert c.get(f"/api/procurement/budgets/{code}", headers=acct).json()["left"] == before + 24000


def test_university_rollup_is_super_admin_only_and_counts_by_college_code(school):
    db, acc, c = school
    sup, adm = sign_in(c, acc["super_admin"]), sign_in(c, acc["admin"])
    assert c.get("/api/university/colleges", headers=adm).status_code == 403
    rows = c.get("/api/university/colleges", headers=sup)
    assert rows.status_code == 200, rows.text
    items = rows.json()["items"]
    assert items and sum(x["students"] for x in items) >= 2
    assert all("name" not in x or isinstance(x["students"], int) for x in items)


def test_recovery_code_works_once_and_an_admin_can_reset_a_lost_phone(school):
    import time

    from app.security import totp

    db, acc, c = school
    login_id = acc["clerk"]
    hdr = sign_in(c, login_id)
    secret = c.post("/api/auth/me/2fa/start", headers=hdr).json()["secret"]
    on = c.post("/api/auth/me/2fa/confirm", json={"code": totp._code(secret, int(time.time() // 30))}, headers=hdr)
    codes = on.json()["recovery_codes"]
    assert len(codes) == 8
    body = {"identifier": login_id, "password": "demo-pass-2026"}
    assert c.post("/api/auth/login", json={**body, "code": codes[0]}).status_code == 200
    assert c.post("/api/auth/login", json={**body, "code": codes[0]}).status_code == 401  # once only
    assert c.post("/api/auth/login", json={**body, "code": "aaaa-bbbb"}).status_code == 401
    adm = sign_in(c, acc["admin"])
    assert c.post(f"/api/auth/admin/staff/{login_id}/2fa-reset", headers=hdr).status_code == 403
    assert c.post(f"/api/auth/admin/staff/{acc['admin']}/2fa-reset", headers=adm).status_code == 403  # not one's own
    assert c.post(f"/api/auth/admin/staff/{login_id}/2fa-reset", headers=adm).status_code == 200
    assert c.post("/api/auth/login", json=body).status_code == 200  # no code needed any more


def test_a_suspension_blocks_gate_passes_unpaid_fines_block_no_dues_and_sos_shows_the_guardian(school):
    db, acc, c = school
    stu, ward = sign_in(c, acc["student (hosteller)"]), sign_in(c, acc["warden"])
    reg = acc["student (hosteller)"]
    c.put("/api/me/local-guardian", json={"full_name": "R Das", "mobile": "9876543210", "relation": "Uncle", "address": "Unit 4, Bhubaneswar"}, headers=stu)
    sos = c.post("/api/sos", json={"kind": "medical", "note": "chest pain", "place": "Block A"}, headers=stu)
    assert sos.status_code in (200, 201), sos.text
    seen = [a for a in c.get("/api/sos", headers=ward).json()["items"] if a["registration_no"] == reg]
    assert seen and seen[0]["local_guardian"]["mobile"] == "9876543210"
    start = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    end = (datetime.now(UTC) + timedelta(hours=6)).isoformat()
    pass_body = {"type": "day_out", "from_at": start, "to_at": end, "destination": "Town", "reason": "Shopping"}
    made = c.post("/api/discipline", json={"registration_no": reg, "kind": "suspension", "reason": "Repeated misconduct in the hostel"}, headers=ward)
    assert made.status_code == 201, made.text
    blocked = c.post("/api/gatepasses", json=pass_body, headers=stu)
    assert blocked.status_code == 422 and "suspension" in blocked.text


def test_an_unpaid_disciplinary_fine_counts_as_owed_for_no_dues(school):
    from app.workflows import certificate as cert

    db, acc, c = school
    me = _stu(db, acc["student (hosteller)"])
    before = cert.outstanding(db, me.id)
    ward = sign_in(c, acc["warden"])
    assert c.post("/api/discipline", json={"registration_no": acc["student (hosteller)"], "kind": "fine", "reason": "Damage to a hostel fan", "fine_amount": 300}, headers=ward).status_code == 201
    db.expire_all()
    assert cert.outstanding(db, me.id) == before + 300


def test_offboarding_signs_the_person_out_hands_over_work_and_never_for_oneself(school):
    db, acc, c = school
    hr, fac = sign_in(c, acc["hr officer"]), sign_in(c, acc["faculty"])
    leaving, heir = acc["faculty"], acc["proctor"]
    assert c.get(f"/api/hr/offboard/{leaving}", headers=fac).status_code == 403
    assert c.post(f"/api/hr/offboard/{leaving}", json={"handover_to": heir}, headers=fac).status_code == 403
    pre = c.get(f"/api/hr/offboard/{leaving}", headers=hr)
    assert pre.status_code == 200 and "classes_taught" in pre.json()
    assert c.post(f"/api/hr/offboard/{acc['hr officer']}", json={"handover_to": heir}, headers=hr).status_code == 403  # not oneself
    assert c.post(f"/api/hr/offboard/{leaving}", json={"handover_to": leaving}, headers=hr).status_code == 422
    done = c.post(f"/api/hr/offboard/{leaving}", json={"handover_to": heir}, headers=hr)
    assert done.status_code == 200, done.text
    assert c.get("/api/staff-today", headers=fac).status_code == 401  # the old token no longer works
    assert c.post("/api/auth/login", json={"identifier": leaving, "password": "demo-pass-2026"}).status_code == 401
    assert c.post(f"/api/hr/offboard/{leaving}", json={"handover_to": heir}, headers=hr).status_code == 422  # already left


def test_a_college_lock_keeps_other_colleges_students_out(school, monkeypatch):
    from app.config import settings

    db, acc, c = school
    reg = acc["student (hosteller)"]
    assert c.post("/api/auth/login", json={"identifier": reg, "password": "demo-pass-2026"}).status_code == 200
    monkeypatch.setattr(settings, "college_code", reg[4:7])  # our own college: still fine
    assert c.post("/api/auth/login", json={"identifier": reg, "password": "demo-pass-2026"}).status_code == 200
    monkeypatch.setattr(settings, "college_code", "999")  # another college's installation
    assert c.post("/api/auth/login", json={"identifier": reg, "password": "demo-pass-2026"}).status_code == 401
    assert c.post("/api/auth/login", json={"identifier": acc["clerk"], "password": "demo-pass-2026"}).status_code == 200  # staff unaffected
    # a token issued earlier stops working too
    monkeypatch.setattr(settings, "college_code", "")
    token = sign_in(c, reg)
    monkeypatch.setattr(settings, "college_code", "999")
    assert c.get("/api/me/local-guardian", headers=token).status_code == 401
