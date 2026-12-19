# ruff: noqa: E501
"""Clubs: leaders appointed by the admin, posts (announcements, openings, auditions, events),
sign-up forms the leaders build and change, and the sign-ups themselves."""

import csv
import io
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Staff, Student
from app.models.clubs import (
    POST_KINDS,
    Club,
    ClubFollow,
    ClubForm,
    ClubLeader,
    ClubMember,
    ClubPost,
    ClubSignup,
)
from app.notify import service as notify
from app.security.principal import Principal

QTYPES = ("text", "long_text", "number", "choice", "multi", "yes_no")


class ClubError(eng.EngineError):
    pass


# ------------------------------------------------------------ who leads what


def led_clubs(session: Session, who: Principal) -> set[int]:
    if who.kind != "student":
        return set()
    return set(session.scalars(select(ClubLeader.club_id).where(ClubLeader.student_id == who.id)))


def can_lead(session: Session, who: Principal, club_id: int) -> bool:
    """A student the admin appointed for this club, or the administration itself."""
    if who.kind == "staff":
        return who.has_role("admin", "super_admin")
    return club_id in led_clubs(session, who)


def _need_lead(session: Session, who: Principal, club_id: int) -> Club:
    club = session.get(Club, club_id)
    if club is None or not can_lead(session, who, club_id):
        raise eng.NotAllowed("not found" if club is None else "only a club leader can do this")
    return club


# ------------------------------------------------------------ admin


def create_club(
    session: Session, who: Principal, name: str, category: str, description: str
) -> Club:
    if not who.has_role("admin", "super_admin"):
        raise eng.NotAllowed("not allowed")
    name = name.strip()
    if not 3 <= len(name) <= 80:
        raise ClubError("give the club a name")
    if session.scalar(select(Club.id).where(func.lower(Club.name) == name.lower())):
        raise ClubError("a club with this name already exists")
    c = Club(
        name=name, category=(category or "general")[:30], description=(description or "")[:1000]
    )
    session.add(c)
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="club.create",
                 object_type="club", object_id=c.id)  # fmt: skip
    return c


def set_leader(
    session: Session, who: Principal, club_id: int, registration_no: str, on: bool
) -> dict:
    if not who.has_role("admin", "super_admin"):
        raise eng.NotAllowed("not allowed")
    club = session.get(Club, club_id)
    s = session.scalar(select(Student).where(Student.registration_no == registration_no.strip()))
    if club is None or s is None:
        raise ClubError("club or student not found")
    row = session.get(ClubLeader, (club.id, s.id))
    staff = session.get(Staff, who.id)
    if on and row is None:
        if s.academic_status != "active":
            raise ClubError("only an active student can lead a club")
        session.add(ClubLeader(club_id=club.id, student_id=s.id, assigned_by_staff_id=staff.id,
                               at=datetime.now(UTC)))  # fmt: skip
        notify.enqueue(session, ("student", s.id), "club.leader", {"club": club.name},
                       dedupe=f"club:{club.id}:leader:{s.id}")  # fmt: skip
    elif not on and row is not None:
        session.delete(row)
    audit.record(session, actor_kind="staff", actor_key=who.key,
                 action="club.leader_add" if on else "club.leader_remove", object_type="club",
                 object_id=club.id, detail={"student": s.registration_no})  # fmt: skip
    session.flush()
    return {"club_id": club.id, "leaders": leaders(session, club.id)}


def leaders(session: Session, club_id: int) -> list[dict]:
    rows = session.execute(
        select(Student.registration_no, Student.full_name)
        .join(ClubLeader, ClubLeader.student_id == Student.id)
        .where(ClubLeader.club_id == club_id)
        .order_by(Student.full_name)
    ).all()
    return [{"registration_no": r, "name": n} for r, n in rows]


# ------------------------------------------------------------ browsing


def _club_dict(session: Session, who: Principal, c: Club, follows: set[int], led: set[int]) -> dict:
    members = session.scalar(
        select(func.count()).select_from(ClubMember).where(ClubMember.club_id == c.id)
    )
    followers = session.scalar(
        select(func.count()).select_from(ClubFollow).where(ClubFollow.club_id == c.id)
    )
    return {"id": c.id, "name": c.name, "category": c.category, "description": c.description,
            "members": members or 0, "followers": followers or 0, "following": c.id in follows,
            "leader": c.id in led or (who.kind == "staff" and who.has_role("admin", "super_admin")),
            "leaders": leaders(session, c.id)}  # fmt: skip


def list_clubs(session: Session, who: Principal) -> list[dict]:
    follows = (
        set(session.scalars(select(ClubFollow.club_id).where(ClubFollow.student_id == who.id)))
        if who.kind == "student" else set()
    )  # fmt: skip
    led = led_clubs(session, who)
    return [_club_dict(session, who, c, follows, led)
            for c in session.scalars(select(Club).where(Club.active.is_(True)).order_by(Club.name))]  # fmt: skip


def follow(session: Session, who: Principal, club_id: int, on: bool) -> None:
    if who.kind != "student" or session.get(Club, club_id) is None:
        raise eng.NotAllowed("not found")
    row = session.get(ClubFollow, (club_id, who.id))
    if on and row is None:
        session.add(ClubFollow(club_id=club_id, student_id=who.id))
    elif not on and row is not None:
        session.delete(row)
    session.flush()


def _post_dict(
    session: Session, who: Principal, p: ClubPost, my: dict[int, ClubSignup], led: set[int]
) -> dict:
    club = session.get(Club, p.club_id)
    n = session.scalar(
        select(func.count()).select_from(ClubSignup)
        .where(ClubSignup.post_id == p.id, ClubSignup.status != "withdrawn")
    )  # fmt: skip
    mine = my.get(p.id)
    now = datetime.now(UTC)
    closed = p.status != "published" or (p.deadline is not None and p.deadline < now)
    form = session.get(ClubForm, p.form_id) if p.form_id else None
    return {
        "id": p.id, "club_id": p.club_id, "club": club.name, "kind": p.kind, "title": p.title,
        "body": p.body, "event_at": p.event_at.isoformat() if p.event_at else None,
        "deadline": p.deadline.isoformat() if p.deadline else None, "capacity": p.capacity,
        "signups": n or 0, "status": "closed" if closed else p.status,
        "open": not closed and (p.capacity is None or (n or 0) < p.capacity)
                and p.kind in ("opening", "audition", "event") and p.form_id is not None,
        "created_at": p.created_at.isoformat(),
        "form": {"id": form.id, "questions": form.questions} if form else None,
        "my_signup": {"status": mine.status, "answers": mine.answers, "note": mine.note} if mine else None,
        "leader": p.club_id in led or (who.kind == "staff" and who.has_role("admin", "super_admin")),
    }  # fmt: skip


def feed(
    session: Session, who: Principal, club_id: int | None = None, limit: int = 50
) -> list[dict]:
    stmt = (
        select(ClubPost)
        .where(ClubPost.status != "withdrawn")
        .order_by(ClubPost.id.desc())
        .limit(limit)
    )
    if club_id:
        stmt = stmt.where(ClubPost.club_id == club_id)
    posts = session.scalars(stmt).all()
    my = {}
    if who.kind == "student":
        my = {
            s.post_id: s
            for s in session.scalars(select(ClubSignup).where(ClubSignup.student_id == who.id))
        }
    led = led_clubs(session, who)
    return [_post_dict(session, who, p, my, led) for p in posts]


# ------------------------------------------------------------ forms


def clean_questions(raw: list) -> list[dict]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= 20:
        raise ClubError("a form has 1 to 20 questions")
    out, seen = [], set()
    for i, q in enumerate(raw):
        if not isinstance(q, dict):
            raise ClubError("bad question")
        label, typ = str(q.get("label", "")).strip(), q.get("type")
        qid = str(q.get("id") or f"q{i + 1}")[:20]
        if not 2 <= len(label) <= 200 or typ not in QTYPES or qid in seen:
            raise ClubError(f"question {i + 1}: give it a label and a valid type")
        seen.add(qid)
        item = {"id": qid, "label": label, "type": typ, "required": bool(q.get("required", True))}
        if typ in ("choice", "multi"):
            opts = [str(o).strip()[:80] for o in q.get("options", []) if str(o).strip()]
            if len(opts) < 2 or len(opts) > 15:
                raise ClubError(f"question {i + 1}: give 2 to 15 options")
            item["options"] = opts
        out.append(item)
    return out


def save_form(
    session: Session, who: Principal, club_id: int, form_id: int | None, name: str, questions: list
) -> ClubForm:
    _need_lead(session, who, club_id)
    qs = clean_questions(questions)
    name = name.strip()
    if not 2 <= len(name) <= 80:
        raise ClubError("name the form")
    f = session.get(ClubForm, form_id) if form_id else None
    if f is not None and f.club_id != club_id:
        raise eng.NotAllowed("not found")
    if f is None:
        if session.scalar(
            select(ClubForm.id).where(ClubForm.club_id == club_id, ClubForm.name == name)
        ):
            raise ClubError("this club already has a form with that name")
        f = ClubForm(club_id=club_id, name=name, questions=qs, version=1)
        session.add(f)
    else:
        f.name, f.questions, f.version = name, qs, f.version + 1
    session.flush()
    return f


def forms(session: Session, who: Principal, club_id: int) -> list[dict]:
    _need_lead(session, who, club_id)
    return [{"id": f.id, "name": f.name, "version": f.version, "questions": f.questions}
            for f in session.scalars(select(ClubForm).where(ClubForm.club_id == club_id).order_by(ClubForm.name))]  # fmt: skip


# ------------------------------------------------------------ posts


def create_post(
    session: Session, who: Principal, club_id: int, *, kind: str, title: str, body: str,
    event_at: datetime | None, deadline: datetime | None, capacity: int | None, form_id: int | None,
) -> ClubPost:  # fmt: skip
    club = _need_lead(session, who, club_id)
    if kind not in POST_KINDS:
        raise ClubError(f"kind must be one of {list(POST_KINDS)}")
    title, body = title.strip(), body.strip()
    if not 4 <= len(title) <= 140 or not 5 <= len(body) <= 4000:
        raise ClubError("write a title and a message")
    if kind in ("opening", "audition") and form_id is None:
        raise ClubError("openings and auditions need a sign-up form")
    if form_id is not None:
        f = session.get(ClubForm, form_id)
        if f is None or f.club_id != club_id:
            raise ClubError("that form belongs to another club")
    if capacity is not None and not 1 <= capacity <= 5000:
        raise ClubError("capacity must be 1 to 5000")
    if kind == "audition" and event_at is None:
        raise ClubError("an audition notice needs a date and time")
    p = ClubPost(club_id=club_id, kind=kind, title=title, body=body, event_at=event_at,
                 deadline=deadline, capacity=capacity, form_id=form_id)  # fmt: skip
    if who.kind == "student":
        p.created_by_student_id = who.id
    else:
        p.created_by_staff_id = who.id
    session.add(p)
    session.flush()
    for sid in session.scalars(select(ClubFollow.student_id).where(ClubFollow.club_id == club_id)):
        notify.enqueue(session, ("student", sid), "club.post",
                       {"club": club.name, "title": title[:80]}, dedupe=f"clubpost:{p.id}:{sid}")  # fmt: skip
    audit.record(session, actor_kind=who.kind, actor_key=who.key, action="club.post",
                 object_type="club_post", object_id=p.id, detail={"kind": kind})  # fmt: skip
    return p


def close_post(session: Session, who: Principal, post_id: int, withdraw: bool) -> ClubPost:
    p = session.get(ClubPost, post_id)
    if p is None:
        raise eng.NotAllowed("not found")
    _need_lead(session, who, p.club_id)
    p.status = "withdrawn" if withdraw else "closed"
    session.flush()
    return p


# ------------------------------------------------------------ sign-ups


def _validate(questions: list[dict], answers: dict) -> dict:
    out = {}
    for q in questions:
        v = answers.get(q["id"])
        blank = v is None or v == "" or v == []
        if blank:
            if q["required"]:
                raise ClubError(f"answer: {q['label']}")
            continue
        t = q["type"]
        if t in ("text", "long_text"):
            v = str(v).strip()[: 2000 if t == "long_text" else 300]
        elif t == "number":
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise ClubError(f"{q['label']}: write a number") from None
        elif t == "yes_no":
            if v not in (True, False, "yes", "no"):
                raise ClubError(f"{q['label']}: choose yes or no")
            v = v in (True, "yes")
        elif t == "choice":
            if v not in q["options"]:
                raise ClubError(f"{q['label']}: choose one of the options")
        elif t == "multi":
            if not isinstance(v, list) or any(x not in q["options"] for x in v):
                raise ClubError(f"{q['label']}: choose from the options")
        out[q["id"]] = v
    return out


def sign_up(session: Session, who: Principal, post_id: int, answers: dict) -> ClubSignup:
    if who.kind != "student":
        raise eng.NotAllowed("only students sign up")
    p = session.get(ClubPost, post_id, with_for_update=True)
    if p is None or p.status == "withdrawn":
        raise eng.NotAllowed("not found")
    now = datetime.now(UTC)
    if p.status != "published" or (p.deadline and p.deadline < now) or p.form_id is None:
        raise ClubError("sign-ups for this are closed")
    s = session.get(Student, who.id)
    if s.academic_status != "active":
        raise ClubError("sign-ups are not available for your academic status")
    form = session.get(ClubForm, p.form_id)
    row = session.scalar(
        select(ClubSignup).where(ClubSignup.post_id == p.id, ClubSignup.student_id == s.id)
    )
    if row is not None and row.status in ("selected", "rejected"):
        raise ClubError("a decision has already been made on your sign-up")
    taken = session.scalar(
        select(func.count()).select_from(ClubSignup)
        .where(ClubSignup.post_id == p.id, ClubSignup.status != "withdrawn")
    )  # fmt: skip
    if p.capacity and (row is None or row.status == "withdrawn") and (taken or 0) >= p.capacity:
        raise ClubError("this is full")
    clean = _validate(form.questions, answers or {})
    if row is None:
        row = ClubSignup(post_id=p.id, student_id=s.id, answers=clean, form_snapshot=form.questions)
        session.add(row)
    else:
        row.answers, row.form_snapshot, row.status = clean, form.questions, "applied"
    session.flush()
    return row


def withdraw(session: Session, who: Principal, post_id: int) -> None:
    row = session.scalar(
        select(ClubSignup).where(ClubSignup.post_id == post_id, ClubSignup.student_id == who.id)
    )
    if row is None or row.status in ("withdrawn", "selected", "rejected"):
        raise ClubError("nothing to withdraw")
    row.status = "withdrawn"
    session.flush()


def signups(session: Session, who: Principal, post_id: int) -> dict:
    p = session.get(ClubPost, post_id)
    if p is None:
        raise eng.NotAllowed("not found")
    _need_lead(session, who, p.club_id)
    rows = session.execute(
        select(ClubSignup, Student)
        .join(Student, Student.id == ClubSignup.student_id)
        .where(ClubSignup.post_id == p.id, ClubSignup.status != "withdrawn")
        .order_by(ClubSignup.id)
    ).all()
    form = session.get(ClubForm, p.form_id) if p.form_id else None
    return {
        "post": {"id": p.id, "title": p.title, "kind": p.kind},
        "questions": form.questions if form else [],
        "items": [
            {"id": su.id, "registration_no": st.registration_no, "name": st.full_name,
             "branch": st.branch.name, "status": su.status, "note": su.note, "answers": su.answers,
             "snapshot": su.form_snapshot, "at": su.created_at.isoformat()}
            for su, st in rows
        ],
    }  # fmt: skip


def decide(
    session: Session, who: Principal, signup_id: int, status: str, note: str | None
) -> ClubSignup:
    su = session.get(ClubSignup, signup_id)
    if su is None:
        raise eng.NotAllowed("not found")
    p = session.get(ClubPost, su.post_id)
    club = _need_lead(session, who, p.club_id)
    if status not in ("shortlisted", "selected", "rejected", "applied"):
        raise ClubError("status must be shortlisted, selected or rejected")
    if su.status == "withdrawn":
        raise ClubError("the student withdrew")
    su.status, su.note = status, (note or "").strip()[:300] or None
    if status == "selected" and p.kind in ("opening", "audition"):
        if session.get(ClubMember, (club.id, su.student_id)) is None:
            session.add(
                ClubMember(club_id=club.id, student_id=su.student_id, joined_at=datetime.now(UTC))
            )
    if status in ("shortlisted", "selected", "rejected"):
        notify.enqueue(session, ("student", su.student_id), "club.decision",
                       {"club": club.name, "title": p.title[:80], "result": status},
                       dedupe=f"clubdec:{su.id}:{status}")  # fmt: skip
    audit.record(session, actor_kind=who.kind, actor_key=who.key, action="club.decide",
                 object_type="club_signup", object_id=su.id, detail={"status": status})  # fmt: skip
    session.flush()
    return su


def signups_csv(session: Session, who: Principal, post_id: int) -> str:
    data = signups(session, who, post_id)
    out = io.StringIO()
    w = csv.writer(out)
    qs = data["questions"]
    w.writerow(["registration_no", "name", "branch", "status", *[q["label"] for q in qs]])
    for it in data["items"]:
        w.writerow([it["registration_no"], it["name"], it["branch"], it["status"],
                    *[(", ".join(a) if isinstance(a := it["answers"].get(q["id"], ""), list) else a)
                      for q in qs]])  # fmt: skip
    return out.getvalue()
