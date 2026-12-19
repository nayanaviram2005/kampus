from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api import auth as auth_api
from app.api import certificates as cert_api
from app.api.deps import get_session
from app.main import app
from app.models import Branch, Staff, Student, StudentDue
from app.security.ratelimit import RateLimiter
from app.seed.demo import DEMO_PASSWORD, seed_demo_accounts
from app.seed.generate import seed_database
from app.services.auth import create_credential


@pytest.fixture
def api(db):
    seed_database(db, today=datetime.now(UTC).date(), scale=0.15)
    acc = dict(seed_demo_accounts(db))
    hod = db.scalars(select(Staff).where(Staff.staff_code == acc["hod"])).one()
    dept = next(r.department_id for r in hod.roles if r.role == "hod")
    own = db.scalars(
        select(Student).join(Branch).where(Branch.department_id == dept,
                                           Student.academic_status == "active").limit(1)
    ).one()  # fmt: skip
    other = db.scalars(
        select(Student).join(Branch).where(Branch.department_id != dept,
                                           Student.academic_status == "active").limit(1)
    ).one()  # fmt: skip
    for s in (own, other):
        create_credential(db, student=s, password=DEMO_PASSWORD, must_change=False)
    # a second HoD from a different department
    rival = db.scalars(
        select(Staff)
        .join(Staff.roles.property.mapper.class_)
        .where(Staff.roles.any(role="hod", department_id=other.branch.department_id))
    ).first()
    if rival and rival.staff_code not in acc.values():
        create_credential(db, staff=rival, password=DEMO_PASSWORD, must_change=False)
    db.flush()
    app.dependency_overrides[get_session] = lambda: db
    auth_api.limiter = RateLimiter(10_000)
    cert_api.verify_limiter = RateLimiter(10_000)
    yield db, acc, own, other, rival, TestClient(app)
    app.dependency_overrides.clear()


def login(c, code):
    r = c.post("/api/auth/login", json={"identifier": code, "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def ask(c, h, ctype="bonafide", purpose="Education loan application", **kw):
    return c.post("/api/certificates", json={"type": ctype, "purpose": purpose, **kw}, headers=h)


def act(c, h, ref, action, **kw):
    return c.post(f"/api/certificates/{ref}/actions", json={"action": action, **kw}, headers=h)


def test_bonafide_is_issued_by_the_clerk_and_verifies_publicly(api):
    db, acc, own, _, _, c = api
    s, clerk = login(c, own.registration_no), login(c, acc["clerk"])
    ref = ask(c, s).json()["reference"]
    assert ref.startswith("CRT-")
    assert c.get(f"/api/certificates/{ref}/document", headers=s).status_code == 409
    assert act(c, clerk, ref, "take").json()["status"] == "in_review"
    assert act(c, s, ref, "issue_direct").status_code == 403  # students do not issue
    assert act(c, clerk, ref, "issue_direct").json()["status"] == "issued"

    doc = c.get(f"/api/certificates/{ref}/document", headers=s).json()
    assert doc["student"] == own.full_name and doc["registration_no"] == own.registration_no
    assert doc["programme"] and doc["college"] == "Trident Academy of Technology"
    check = c.get(f"/api/verify/{doc['verify_code']}").json()  # no login
    assert check["valid"] is True and check["student"] == own.full_name
    assert own.registration_no not in str(check) and check["registration_no_masked"].count("*") == 4


def test_forged_or_edited_codes_do_not_verify(api):
    db, acc, own, _, _, c = api
    s, clerk = login(c, own.registration_no), login(c, acc["clerk"])
    ref = ask(c, s).json()["reference"]
    act(c, clerk, ref, "take"), act(c, clerk, ref, "issue_direct")
    code = c.get(f"/api/certificates/{ref}/document", headers=s).json()["verify_code"]
    _, number, stamp, sig = code.split(".")
    for bad in (
        f"CV1.{number}.{int(stamp) + 1}.{sig}",
        f"CV1.CRT-2026-999999.{stamp}.{sig}",
        code[:-3] + "AAA",
        "nonsense",
    ):
        assert c.get(f"/api/verify/{bad}").json()["valid"] is False


def test_character_certificate_needs_the_students_own_hod(api):
    db, acc, own, other, rival, c = api
    s, clerk, hod = login(c, own.registration_no), login(c, acc["clerk"]), login(c, acc["hod"])
    ref = ask(c, s, "character", "Scholarship").json()["reference"]
    act(c, clerk, ref, "take")
    assert act(c, clerk, ref, "issue_direct").status_code == 403  # clerk may not sign this type
    assert act(c, clerk, ref, "send_for_signature").json()["status"] == "awaiting_signature"
    assert act(c, clerk, ref, "issue").status_code == 403
    if rival:  # an HoD of another department cannot even see it
        assert (
            c.get(f"/api/certificates/{ref}", headers=login(c, rival.staff_code)).status_code == 404
        )
    assert act(c, hod, ref, "issue").json()["status"] == "issued"


def test_hod_list_shows_only_their_department(api):
    db, acc, own, other, _, c = api
    for student in (own, other):
        ask(c, login(c, student.registration_no), "character", "Higher studies")
    refs = [
        i["reference"]
        for i in c.get("/api/certificates", headers=login(c, acc["hod"])).json()["items"]
    ]
    assert len(refs) == 1
    assert len(c.get("/api/certificates", headers=login(c, acc["clerk"])).json()["items"]) == 2
    assert c.get("/api/certificates", headers=login(c, acc["guard"])).json()["items"] == []


def test_no_dues_cannot_be_issued_while_money_is_owed(api):
    db, acc, own, _, _, c = api
    for due in db.scalars(select(StudentDue).where(StudentDue.student_id == own.id)):
        due.amount_paid = due.amount_due
    first_head = db.scalars(select(StudentDue).where(StudentDue.student_id == own.id)).first()
    first_head.amount_paid = 0  # still owes this one
    first_head.amount_due = max(first_head.amount_due, 1)
    db.flush()
    s, clerk, accts, admin = (
        login(c, own.registration_no),
        login(c, acc["clerk"]),
        login(c, acc["accounts"]),
        login(c, acc["admin"]),
    )
    ref = ask(c, s, "no_dues", "Leaving hostel").json()["reference"]
    act(c, clerk, ref, "take"), act(c, clerk, ref, "send_for_signature")
    seen = c.get(f"/api/certificates/{ref}", headers=accts).json()
    assert seen["outstanding_inr"] > 0 and "issue" not in seen["actions"]
    assert act(c, accts, ref, "issue").status_code == 403
    assert act(c, admin, ref, "issue").status_code == 403  # nobody can override the rule
    first_head.amount_paid = first_head.amount_due
    db.flush()
    assert act(c, accts, ref, "issue").json()["status"] == "issued"


def test_asking_for_more_information_loops_back(api):
    db, acc, own, _, _, c = api
    s, clerk = login(c, own.registration_no), login(c, acc["clerk"])
    ref = ask(c, s, "noc", "Internship at Infosys").json()["reference"]
    act(c, clerk, ref, "take")
    assert act(c, clerk, ref, "request_info").status_code == 422
    assert (
        act(c, clerk, ref, "request_info", note="Attach the offer letter number").json()["status"]
        == "needs_info"
    )
    assert act(c, s, ref, "provide_info").status_code == 422
    assert (
        act(c, s, ref, "provide_info", note="Offer letter INF/2026/118").json()["status"]
        == "in_review"
    )


def test_rules_on_asking(api):
    db, acc, own, _, _, c = api
    s = login(c, own.registration_no)
    assert ask(c, s, "diploma").status_code == 422
    assert ask(c, s, purpose="x").status_code == 422
    assert ask(c, s, copies=9).status_code == 422
    first = ask(c, s)
    assert first.status_code == 201
    dup = ask(c, s)
    assert dup.status_code == 422 and first.json()["reference"] in dup.json()["detail"]
    assert ask(c, s, "noc").status_code == 201  # a different type is fine
    assert ask(c, login(c, acc["clerk"])).status_code == 403
    own.academic_status = "passed_out"
    db.flush()
    assert ask(c, s, "bonafide", "Anything at all").status_code == 422  # not for alumni
    assert ask(c, s, "character", "Job application").status_code == 201  # but this one is


def test_withdraw_and_reject_rules(api):
    db, acc, own, _, _, c = api
    s, clerk = login(c, own.registration_no), login(c, acc["clerk"])
    ref = ask(c, s).json()["reference"]
    assert act(c, clerk, ref, "reject").status_code == 422
    assert (
        act(c, clerk, ref, "reject", note="Not enrolled this term").json()["status"] == "rejected"
    )
    ref2 = ask(c, s).json()["reference"]
    assert act(c, s, ref2, "withdraw").json()["status"] == "withdrawn"
    assert act(c, s, ref2, "withdraw").status_code == 409


def test_revocation_makes_the_code_invalid(api):
    db, acc, own, _, _, c = api
    s, clerk, admin = login(c, own.registration_no), login(c, acc["clerk"]), login(c, acc["admin"])
    ref = ask(c, s).json()["reference"]
    act(c, clerk, ref, "take"), act(c, clerk, ref, "issue_direct")
    code = c.get(f"/api/certificates/{ref}/document", headers=s).json()["verify_code"]
    assert act(c, clerk, ref, "revoke", note="issued in error").status_code == 403
    assert act(c, admin, ref, "revoke").status_code == 422
    assert act(c, admin, ref, "revoke", note="issued in error").json()["status"] == "revoked"
    out = c.get(f"/api/verify/{code}").json()
    assert out["valid"] is False and "revoked" in out["reason"]
    assert c.get(f"/api/certificates/{ref}/document", headers=s).status_code == 409


def test_idempotent_submission_and_public_rate_limit(api):
    db, acc, own, _, _, c = api
    h = {**login(c, own.registration_no), "Idempotency-Key": "abc"}
    a, b = ask(c, h).json(), ask(c, h).json()
    assert a["reference"] == b["reference"] and b["replayed"] is True
    cert_api.verify_limiter = RateLimiter(2)
    assert [c.get("/api/verify/x").status_code for _ in range(4)] == [200, 200, 429, 429]


def test_students_cannot_see_each_others_requests(api):
    db, acc, own, other, _, c = api
    ref = ask(c, login(c, own.registration_no)).json()["reference"]
    h = login(c, other.registration_no)
    assert c.get(f"/api/certificates/{ref}", headers=h).status_code == 404
    assert c.get("/api/certificates", headers=h).json()["items"] == []
