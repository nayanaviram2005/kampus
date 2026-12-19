import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.db import engine
from app.engine import audit
from app.engine import requests as eng
from app.engine.idempotency import KeyReused, fingerprint, run_once
from app.engine.workflow import ASSIGNEE, REQUESTER, SYSTEM, Workflow, move, register
from app.models import AuditLog, RequestEvent
from app.models.base import Base
from app.security.principal import Principal, RoleScope
from app.seed.generate import seed_database

T0 = datetime(2026, 12, 6, 10, 0, tzinfo=UTC)

DEMO = register(
    Workflow(
        kind="demo",
        prefix="DEM",
        initial="open",
        terminal=frozenset({"done", "rejected"}),
        transitions=(
            move("assign", "open", "assigned", {"warden"}),
            move("start", "assigned", "working", {ASSIGNEE}),
            move("finish", "working", "done", {ASSIGNEE, "admin"}),
            move("reject", {"open", "assigned"}, "rejected", {"warden"}, needs_note=True),
            move("withdraw", {"open", "assigned"}, "rejected", {REQUESTER}),
            move("auto_close", "open", "done", {SYSTEM}),
        ),
        sla_hours={"open": 24, "assigned": 48},
        escalation_hours=12,
        max_escalation=2,
    )  # fmt: skip
)


def staff(id_, key, role):
    return Principal("staff", id_, key, scopes=(RoleScope(role),))


WARDEN, OTHER_WARDEN = staff(900, "W1", "warden"), staff(901, "W2", "warden")


@pytest.fixture
def world(db):
    seed_database(db, today=T0.date(), scale=0.05)
    from app.models import Staff, Student

    student = db.scalars(select(Student).limit(1)).one()
    staff_ids = db.scalars(select(Staff.id).order_by(Staff.id).limit(2)).all()
    me = Principal("student", student.id, student.registration_no)
    assignee = staff(staff_ids[0], "A1", "faculty")
    return db, student, me, assignee


def make(db, student, me, **kw):
    return eng.create_request(
        db, kind="demo", requester_student_id=student.id, actor=me, now=T0, **kw
    )


# ---------- workflow definition ----------


def test_bad_workflow_tables_are_rejected_at_registration():
    with pytest.raises(ValueError, match="terminal"):
        register(Workflow("x", "X", "a", frozenset({"b"}), (move("go", "b", "a", {"admin"}),)))
    with pytest.raises(ValueError, match="no way out"):
        register(Workflow("x", "X", "a", frozenset({"c"}), (move("go", "a", "b", {"admin"}),)))
    with pytest.raises(ValueError, match="nobody"):
        register(Workflow("x", "X", "a", frozenset({"b"}), (move("go", "a", "b", set()),)))
    with pytest.raises(ValueError, match="SLA"):
        register(
            Workflow(
                "x",
                "X",
                "a",
                frozenset({"b"}),
                (move("go", "a", "b", {"admin"}),),
                sla_hours={"b": 1},
            )  # fmt: skip
        )


# ---------- creation and transitions ----------


def test_create_gives_reference_deadline_event_and_audit(world):
    db, student, me, _ = world
    req = make(db, student, me, payload={"note": "hi"})
    assert req.reference.startswith("DEM-2026-") and req.status == "open"
    assert req.sla_due_at == T0 + timedelta(hours=24)
    assert [e.action for e in db.scalars(select(RequestEvent))] == ["created"]
    assert db.scalars(select(AuditLog.action)).all() == ["request.created"]
    assert make(db, student, me).reference != req.reference


def test_happy_path_and_role_checks(world):
    db, student, me, assignee = world
    req = make(db, student, me)
    with pytest.raises(eng.NotAllowed):  # the student may not assign their own request
        eng.transition(db, req.id, "assign", me)
    eng.transition(db, req.id, "assign", WARDEN, assignee_staff_id=assignee.id, now=T0)
    with pytest.raises(eng.NotAllowed):  # a different faculty member is not the assignee
        eng.transition(db, req.id, "start", staff(5000, "Z", "faculty"))
    eng.transition(db, req.id, "start", assignee, now=T0)
    done = eng.transition(db, req.id, "finish", assignee, now=T0 + timedelta(hours=3))
    assert done.status == "done" and done.closed_at and done.sla_due_at is None
    assert done.version == 4


def test_illegal_moves_and_missing_reason_are_refused(world):
    db, student, me, _ = world
    req = make(db, student, me)
    with pytest.raises(eng.BadTransition):
        eng.transition(db, req.id, "finish", WARDEN)
    with pytest.raises(eng.EngineError, match="reason"):
        eng.transition(db, req.id, "reject", WARDEN, note="  ")
    eng.transition(db, req.id, "reject", WARDEN, note="duplicate")
    with pytest.raises(eng.BadTransition):  # terminal means terminal
        eng.transition(db, req.id, "assign", WARDEN)


def test_requester_pseudo_role_is_only_the_owner(world):
    db, student, me, _ = world
    req = make(db, student, me)
    stranger = Principal("student", student.id + 999, "0000000000")
    with pytest.raises(eng.NotAllowed):
        eng.transition(db, req.id, "withdraw", stranger)
    assert eng.transition(db, req.id, "withdraw", me).status == "rejected"


def test_guard_enforces_object_level_scope(world):
    db, student, me, _ = world
    only_w1 = Workflow(
        "guarded", "GRD", "open", frozenset({"closed"}),
        (move("close", "open", "closed", {"warden"}, guard=lambda s, a, r: a.key == "W1"),),
    )  # fmt: skip
    register(only_w1)
    req = eng.create_request(db, kind="guarded", requester_student_id=student.id, actor=me)
    with pytest.raises(eng.NotAllowed):
        eng.transition(db, req.id, "close", OTHER_WARDEN)
    assert eng.available_actions(db, OTHER_WARDEN, req) == []
    assert eng.available_actions(db, WARDEN, req) == ["close"]


def test_available_actions_matches_what_is_allowed(world):
    db, student, me, _ = world
    req = make(db, student, me)
    assert eng.available_actions(db, me, req) == ["withdraw"]
    assert sorted(eng.available_actions(db, WARDEN, req)) == ["assign", "reject"]


def test_stale_version_is_a_conflict(world):
    db, student, me, _ = world
    req = make(db, student, me)
    seen = req.version
    eng.transition(db, req.id, "assign", WARDEN)
    with pytest.raises(eng.Conflict):
        eng.transition(db, req.id, "reject", WARDEN, note="x", expected_version=seen)


def test_failed_transition_leaves_no_trace(world):
    db, student, me, _ = world
    req = make(db, student, me)
    before = (db.scalar(text("SELECT count(*) FROM audit_log")), req.version)
    with pytest.raises(eng.NotAllowed):
        eng.transition(db, req.id, "assign", me)
    assert (db.scalar(text("SELECT count(*) FROM audit_log")), req.version) == before


# ---------- SLA and escalation ----------


def test_escalation_ladder_and_idempotent_sweep(world):
    db, student, me, _ = world
    req = make(db, student, me)  # due T0+24h
    assert eng.escalate_overdue(db, now=T0 + timedelta(hours=23)) == 0
    t1 = T0 + timedelta(hours=25)
    assert eng.escalate_overdue(db, now=t1) == 1
    assert eng.escalate_overdue(db, now=t1) == 0  # running again does nothing
    db.refresh(req)
    assert (req.escalation_level, req.sla_breached_at) == (1, t1)
    assert req.sla_due_at == t1 + timedelta(hours=12)
    eng.escalate_overdue(db, now=t1 + timedelta(hours=13))
    eng.escalate_overdue(db, now=t1 + timedelta(hours=26))  # top of ladder
    db.refresh(req)
    assert req.escalation_level == 2 and req.sla_due_at is None
    actions = [e.action for e in db.scalars(select(RequestEvent).order_by(RequestEvent.id))]
    assert actions == ["created", "escalated", "escalated", "overdue_unresolved"]
    assert eng.escalate_overdue(db, now=t1 + timedelta(days=30)) == 0


def test_closed_requests_never_escalate_and_a_new_state_resets_the_clock(world):
    db, student, me, _ = world
    a, b = make(db, student, me), make(db, student, me)
    eng.transition(db, a.id, "withdraw", me, now=T0)
    eng.escalate_overdue(db, now=T0 + timedelta(hours=30))  # only b was open and overdue
    db.refresh(a), db.refresh(b)
    assert a.escalation_level == 0 and b.escalation_level == 1
    eng.transition(db, b.id, "assign", WARDEN, now=T0 + timedelta(hours=31))
    db.refresh(b)
    assert b.sla_due_at == T0 + timedelta(hours=31 + 48) and b.sla_breached_at is None


def test_system_actor_can_only_do_system_moves(world):
    db, student, me, _ = world
    req = make(db, student, me)
    with pytest.raises(eng.NotAllowed):
        eng.transition(db, req.id, "assign", eng.SYSTEM_ACTOR)
    assert eng.transition(db, req.id, "auto_close", eng.SYSTEM_ACTOR).status == "done"


# ---------- audit chain ----------


def test_chain_verifies_and_links(world):
    db, student, me, _ = world
    req = make(db, student, me)
    eng.transition(db, req.id, "assign", WARDEN)
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id)).all()
    assert rows[0].prev_hash == audit.GENESIS and rows[1].prev_hash == rows[0].hash
    assert audit.verify_chain(db) == audit.ChainReport(True, 2)


def test_trigger_refuses_update_and_delete(world):
    db, student, me, _ = world
    make(db, student, me)
    for sql in ("UPDATE audit_log SET action = 'x'", "DELETE FROM audit_log"):
        with pytest.raises(DBAPIError, match="append-only"):
            with db.begin_nested():
                db.execute(text(sql))


def test_tampering_is_detected_even_if_the_trigger_is_bypassed(world):
    db, student, me, _ = world
    req = make(db, student, me)
    eng.transition(db, req.id, "assign", WARDEN)
    eng.transition(db, req.id, "reject", WARDEN, note="because")
    db.execute(text("ALTER TABLE audit_log DISABLE TRIGGER USER"))
    second = "(SELECT min(id)+1 FROM audit_log)"
    db.execute(text(f"UPDATE audit_log SET actor_key = 'MALLORY' WHERE id = {second}"))  # noqa: S608
    report = audit.verify_chain(db)
    assert not report.ok and report.reason == "entry content was changed"
    db.execute(text("UPDATE audit_log SET actor_key = 'W1' WHERE actor_key = 'MALLORY'"))
    assert audit.verify_chain(db).ok
    db.execute(text(f"DELETE FROM audit_log WHERE id = {second}"))  # noqa: S608
    report = audit.verify_chain(db)
    assert not report.ok and report.reason == "link to previous entry is broken"


def test_audit_entries_roll_back_with_the_transaction(world):
    db, student, me, _ = world
    with db.begin_nested() as sp:
        make(db, student, me)
        sp.rollback()
    assert db.scalar(text("SELECT count(*) FROM audit_log")) == 0


# ---------- idempotency ----------


def test_same_key_runs_once_and_replays(world):
    db, student, me, _ = world
    calls = []

    def work():
        calls.append(1)
        return {"reference": make(db, student, me).reference}

    fp = fingerprint("create", {"a": 1})
    first, replay1 = run_once(db, me, "key-1", fp, work)
    second, replay2 = run_once(db, me, "key-1", fp, work)
    assert (replay1, replay2) == (False, True) and first == second and len(calls) == 1
    assert db.scalar(text("SELECT count(*) FROM request")) == 1


def test_key_reuse_with_different_body_is_refused_and_keys_are_per_actor(world):
    db, student, me, _ = world
    run_once(db, me, "k", fingerprint("create", {"a": 1}), lambda: {"ok": 1})
    with pytest.raises(KeyReused):
        run_once(db, me, "k", fingerprint("create", {"a": 2}), lambda: {"ok": 2})
    _, replayed = run_once(db, WARDEN, "k", fingerprint("create", {"a": 2}), lambda: {"ok": 3})
    assert replayed is False


def test_failed_work_releases_the_key(world):
    db, _, me, _ = world
    fp = fingerprint("create", {})

    def boom():
        raise RuntimeError("db hiccup")

    with pytest.raises(RuntimeError):
        with db.begin_nested():
            run_once(db, me, "retry-me", fp, boom)
    _, replayed = run_once(db, me, "retry-me", fp, lambda: {"ok": 1})
    assert replayed is False


# ---------- concurrency (real, separate connections) ----------


@pytest.fixture
def shared_schema():
    """Concurrency needs committed data and several connections, so use a real throwaway schema."""
    schema = f"c_{uuid.uuid4().hex[:10]}"
    with engine.connect() as c:
        c.execute(text(f'CREATE SCHEMA "{schema}"'))
        c.execute(text(f'SET search_path TO "{schema}"'))
        Base.metadata.create_all(c)
        c.commit()
    yield schema
    with engine.connect() as c:
        c.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        c.commit()


def _session(schema):
    conn = engine.connect()
    conn.execute(text(f'SET search_path TO "{schema}"'))
    conn.commit()  # so the Session below owns its transactions and its commits are real
    return Session(bind=conn), conn


def test_parallel_audit_appends_keep_one_unbroken_chain(shared_schema):
    def worker(n):
        s, conn = _session(shared_schema)
        try:
            for i in range(10):
                audit.record(s, actor_kind="staff", actor_key=f"w{n}", action="x",
                             object_type="t", object_id=i)  # fmt: skip
                s.commit()
        finally:
            s.close()
            conn.close()

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    s, conn = _session(shared_schema)
    try:
        assert audit.verify_chain(s) == audit.ChainReport(True, 60)
    finally:
        s.close()
        conn.close()


def test_parallel_duplicate_submissions_create_exactly_one_request(shared_schema):
    from datetime import date

    from app.models import Branch, Department, Student

    s, conn = _session(shared_schema)
    dept = Department(code="C", name="C")
    branch = Branch(code="C", name="C", department=dept)
    student = Student(
        registration_no="2301289262", full_name="T", date_of_birth=date(2005, 1, 1), gender="M",
        mobile="5000000000", college_email="t@x.example", first_admission_date=date(2023, 8, 1),
        branch=branch, residence_type="day_scholar", permanent_address="x",
    )  # fmt: skip
    s.add(student)
    s.commit()
    sid = student.id
    s.close()
    conn.close()

    me = Principal("student", sid, "2301289262")
    results, errors = [], []

    def submit():
        ss, cc = _session(shared_schema)
        try:

            def work():
                return {"ref": eng.create_request(ss, kind="demo", requester_student_id=sid,
                                                  actor=me).reference}  # fmt: skip

            out, replayed = run_once(ss, me, "double-tap", fingerprint("c", {}), work)
            ss.commit()
            results.append((out["ref"], replayed))
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            ss.close()
            cc.close()

    threads = [threading.Thread(target=submit) for _ in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors, errors
    assert len({ref for ref, _ in results}) == 1
    assert sorted(r for _, r in results) == [False, True, True, True, True]
    s, conn = _session(shared_schema)
    assert s.scalar(text("SELECT count(*) FROM request")) == 1
    s.close()
    conn.close()
