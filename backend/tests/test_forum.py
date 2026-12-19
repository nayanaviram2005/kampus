"""Forum: scope, voting, anonymity, escalation, replies, moderation, and the private route."""

from sqlalchemy import select

from app.models import Credential, Student
from app.services import forum as fsvc
from tests import test_fees as tf
from tests.test_fees import sign_in

campus = tf.campus


def students(db, n, branch_id=None):
    q = select(Student).where(Student.academic_status == "active")
    if branch_id:
        q = q.where(Student.branch_id == branch_id)
    return list(db.scalars(q.order_by(Student.registration_no).limit(n)))


def login_as(db, c, reg):
    from app.seed.demo import DEMO_PASSWORD
    from app.services.auth import create_credential

    s = db.scalar(select(Student).where(Student.registration_no == reg))
    if db.scalar(select(Credential.id).where(Credential.student_id == s.id)) is None:
        create_credential(db, student=s, staff=None, password=DEMO_PASSWORD, must_change=False)
        db.flush()
    return sign_in(c, reg)


def post(c, h, **kw):
    body = {"title": "The water cooler on floor two is broken", "category": "facilities",
            "body": "It has been broken for two weeks and nobody has come to fix it.",
            "scope": "college", "anonymous": False, **kw}  # fmt: skip
    return c.post("/api/forum", json=body, headers=h)


def test_vote_escalates_at_threshold_and_a_reply_closes_the_clock(campus, monkeypatch):
    db, acc, c = campus
    monkeypatch.setitem(fsvc.THRESHOLD, "college", 3)
    author = sign_in(c, acc["student (hosteller)"])
    r = post(c, author)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    # own vote refused; three others tip it over
    assert c.post(f"/api/forum/{pid}/vote", headers=author).status_code == 422
    others = [
        s.registration_no
        for s in students(db, 6)
        if s.registration_no != acc["student (hosteller)"]
    ][:3]
    for reg in others:
        h = login_as(db, c, reg)
        v = c.post(f"/api/forum/{pid}/vote", headers=h)
        assert v.status_code == 200, v.text
    d = c.get(f"/api/forum/{pid}", headers=author).json()
    assert d["status"] == "escalated" and d["votes"] == 3 and d["reply_due_at"]

    # voting twice toggles, never double counts
    h0 = login_as(db, c, others[0])
    assert c.post(f"/api/forum/{pid}/vote", headers=h0).json()["voted"] is False

    # a student cannot give the official reply; admin can
    assert c.post(
        f"/api/forum/{pid}/reply", json={"text": "We will fix it this week."}, headers=h0
    ).status_code in (403, 404)
    admin = sign_in(c, acc["admin"])
    ok = c.post(
        f"/api/forum/{pid}/reply", json={"text": "We will fix it this week."}, headers=admin
    )
    assert ok.status_code == 200 and ok.json()["status"] == "answered"
    assert (
        c.post(f"/api/forum/{pid}/resolve", json={"resolved": True}, headers=author).json()[
            "status"
        ]
        == "resolved"
    )


def test_anonymous_author_is_hidden_from_students_but_not_from_moderators(campus):
    db, acc, c = campus
    author = sign_in(c, acc["student (hosteller)"])
    pid = post(c, author, anonymous=True).json()["id"]
    other_reg = next(
        s.registration_no
        for s in students(db, 5)
        if s.registration_no != acc["student (hosteller)"]
    )
    other = login_as(db, c, other_reg)
    seen = c.get(f"/api/forum/{pid}", headers=other).json()
    assert seen["author"] is None and not seen["mine"]
    assert c.get(f"/api/forum/{pid}", headers=author).json()["author"]
    assert c.get(f"/api/forum/{pid}", headers=sign_in(c, acc["admin"])).json()["author"]


def test_scope_is_enforced_and_posting_is_rate_limited(campus):
    db, acc, c = campus
    ds = sign_in(c, acc["student (day scholar)"])  # no hostel
    assert post(c, ds, scope="hostel").status_code == 422
    for i in range(3):
        assert post(c, ds, title=f"A different problem number {i} here").status_code == 201
    assert post(c, ds, title="One problem too many for today").status_code == 422


def test_similar_posts_are_suggested_and_moderators_can_merge_and_hide(campus):
    db, acc, c = campus
    a = sign_in(c, acc["student (hosteller)"])
    p1 = post(c, a).json()["id"]
    other_reg = next(
        s.registration_no
        for s in students(db, 5)
        if s.registration_no != acc["student (hosteller)"]
    )
    b = login_as(db, c, other_reg)
    sim = c.get(
        "/api/forum/similar", params={"title": "water cooler broken on second floor"}, headers=b
    ).json()["items"]
    assert any(i["id"] == p1 for i in sim)
    p2 = post(c, b, title="Water cooler is broken again").json()["id"]

    admin = sign_in(c, acc["admin"])
    assert (
        c.post(
            f"/api/forum/{p2}/moderate", json={"action": "merge", "into": p1}, headers=admin
        ).status_code
        == 422
    )  # reason needed
    m = c.post(
        f"/api/forum/{p2}/moderate",
        json={"action": "merge", "into": p1, "reason": "duplicate"},
        headers=admin,
    )
    assert m.status_code == 200 and m.json()["status"] == "merged"
    assert c.get(f"/api/forum/{p1}", headers=a).json()["votes"] == 1  # p2's author carried over

    assert (
        c.post(
            f"/api/forum/{p1}/moderate", json={"action": "hide", "reason": "abusive"}, headers=a
        ).status_code
        == 403
    )
    assert (
        c.post(
            f"/api/forum/{p1}/moderate", json={"action": "hide", "reason": "abusive"}, headers=admin
        ).status_code
        == 200
    )
    assert all(i["id"] != p1 for i in c.get("/api/forum", headers=b).json()["items"])


def test_private_report_is_invisible_to_admin_and_warden_and_anonymous_to_the_officer(campus):
    db, acc, c = campus
    stu = sign_in(c, acc["student (hosteller)"])
    r = c.post(
        "/api/grievances",
        json={
            "type": "ragging",
            "anonymous": True,
            "text": "Seniors on the third floor are forcing juniors to do chores.",
        },
        headers=stu,
    )
    assert r.status_code == 201, r.text
    ref = r.json()["reference"]
    for role in ("admin", "warden", "clerk", "super_admin"):
        h = sign_in(c, acc[role])
        assert c.get(f"/api/grievances/{ref}", headers=h).status_code == 404, role
        assert c.get("/api/grievances", headers=h).json()["items"] == []
    officer = sign_in(c, acc["grievance"])
    d = c.get(f"/api/grievances/{ref}", headers=officer).json()
    assert d["student"] is None and d["anonymous"]
    assert (
        c.post(f"/api/grievances/{ref}/actions", json={"action": "take"}, headers=officer).json()[
            "status"
        ]
        == "in_review"
    )
    assert (
        c.post(
            f"/api/grievances/{ref}/actions",
            json={"action": "resolve", "note": "Warned and moved."},
            headers=officer,
        ).json()["status"]
        == "resolved"
    )
    # the student still sees their own report
    assert c.get(f"/api/grievances/{ref}", headers=stu).json()["status"] == "resolved"
