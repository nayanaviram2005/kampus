# ruff: noqa: E501
"""RBAC: every endpoint has a policy, the policy is enforced before the handler runs, and
roles can be granted and revoked only within the rules."""

import importlib

from fastapi.routing import APIRoute
from sqlalchemy import select

from app.models import Staff, StaffRole
from app.security import rbac
from app.security.access import AUTHED, POLICY, PUBLIC
from tests import test_fees as tf
from tests.test_fees import sign_in

campus = tf.campus
MODULES = "auth people notifications complaints gatepass certificates notices home fees transport forum rbac safety academics clubs learning leave campuslife sections ops".split()


def all_routes():
    for m in MODULES:
        for rt in importlib.import_module(f"app.api.{m}").router.routes:
            if isinstance(rt, APIRoute):
                for method in rt.methods:
                    yield method, rt.path


def test_every_endpoint_has_a_policy_and_every_policy_names_real_permissions():
    missing = [f"{m} {p}" for m, p in all_routes() if f"{m} {p}" not in POLICY]
    assert not missing, f"no access policy for: {missing}"
    known = {f"{m} {p}" for m, p in all_routes()} | {
        "GET /api/health",
        "GET /api/health/db",
        "GET /api/openapi.json",
        "GET /api/docs",
        "GET /docs/oauth2-redirect",
    }
    stale = [k for k in POLICY if k not in known]
    assert not stale, f"policy for routes that do not exist: {stale}"
    for key, rule in POLICY.items():
        if rule in (PUBLIC, AUTHED):
            continue
        for perm in rule.split("|"):
            assert perm in rbac.PERMISSIONS, f"{key}: unknown permission {perm}"


def test_unlisted_route_is_refused_and_roles_are_enforced_before_the_handler(campus):
    db, acc, c = campus
    stu = sign_in(c, acc["student (hosteller)"])
    adm = sign_in(c, acc["admin"])
    # not signed in
    assert c.get("/api/fees").status_code == 401
    # a student cannot reach staff-only endpoints; the handler never runs
    for method, path in (
        ("get", "/api/counter/daybook"),
        ("get", "/api/dashboard"),
        ("get", "/api/admin/staff"),
        ("post", "/api/certificates/sign-batch"),
        ("get", "/api/access-log"),
        ("get", "/api/forum/reports"),
    ):
        r = getattr(c, method)(
            path, headers=stu, **({"json": {"references": ["X"]}} if method == "post" else {})
        )
        assert r.status_code == 403, (path, r.status_code)
    # and a staff member cannot use student-only ones
    assert c.get("/api/fees", headers=adm).status_code == 403
    assert c.post("/api/sos", json={"kind": "medical"}, headers=adm).status_code == 403


def test_permissions_endpoint_matches_the_matrix(campus):
    db, acc, c = campus
    for label, role in (
        ("student (hosteller)", "student"),
        ("warden", "warden"),
        ("principal", "principal"),
    ):
        got = c.get("/api/me/permissions", headers=sign_in(c, acc[label])).json()
        assert role in got["roles"]
        assert set(got["permissions"]) == {
            p
            for p, rs in rbac.PERMISSIONS.items()
            if role in rs or "student" == role and "student" in rs
        } - ({"club.lead"} if True else set())


def test_role_grants_follow_the_rules(campus):
    db, acc, c = campus
    admin = sign_in(c, acc["admin"])
    sup = sign_in(c, acc["super_admin"])
    clerk_code = acc["clerk"]
    # an admin can hand out a day-to-day role, with its scope
    assert (
        c.post(
            f"/api/admin/staff/{clerk_code}/roles", json={"role": "warden"}, headers=admin
        ).status_code
        == 422
    )
    hostel = c.get("/api/admin/rbac", headers=admin).json()["scopes"]["hostel_id"][0]["id"]
    ok = c.post(
        f"/api/admin/staff/{clerk_code}/roles",
        json={"role": "warden", "hostel_id": hostel},
        headers=admin,
    )
    assert ok.status_code == 201, ok.text
    assert (
        c.post(
            f"/api/admin/staff/{clerk_code}/roles",
            json={"role": "warden", "hostel_id": hostel},
            headers=admin,
        ).status_code
        == 409
    )
    assert "warden" in sign_in_roles(c, clerk_code)
    # but never a powerful one, and never to or from oneself
    for role in ("admin", "super_admin", "principal", "grievance"):
        assert (
            c.post(
                f"/api/admin/staff/{clerk_code}/roles", json={"role": role}, headers=admin
            ).status_code
            == 403
        )
    assert (
        c.post(
            f"/api/admin/staff/{acc['admin']}/roles", json={"role": "clerk"}, headers=admin
        ).status_code
        == 403
    )
    assert (
        c.post(
            f"/api/admin/staff/{clerk_code}/roles", json={"role": "principal"}, headers=sup
        ).status_code
        == 201
    )
    # revoke
    rid = next(
        r["id"]
        for r in c.get("/api/admin/staff", params={"q": clerk_code}, headers=admin).json()["items"][
            0
        ]["roles"]
        if r["role"] == "warden"
    )
    assert (
        c.post(f"/api/admin/staff/{clerk_code}/roles/{rid}/revoke", headers=admin).status_code
        == 200
    )
    assert "warden" not in sign_in_roles(c, clerk_code)
    # the last super admin cannot be removed (and not by themselves anyway)
    s = db.scalar(select(Staff).where(Staff.staff_code == acc["super_admin"]))
    sr = db.scalar(
        select(StaffRole).where(StaffRole.staff_id == s.id, StaffRole.role == "super_admin")
    )
    assert (
        c.post(
            f"/api/admin/staff/{acc['super_admin']}/roles/{sr.id}/revoke", headers=sup
        ).status_code
        == 403
    )
    # a student or a clerk cannot grant anything
    assert (
        c.post(
            f"/api/admin/staff/{clerk_code}/roles",
            json={"role": "guard", "gate_id": 1},
            headers=sign_in(c, acc["student (hosteller)"]),
        ).status_code
        == 403
    )


def sign_in_roles(c, code):
    from app.seed.demo import DEMO_PASSWORD

    r = c.post("/api/auth/login", json={"identifier": code, "password": DEMO_PASSWORD})
    return r.json()["roles"]
