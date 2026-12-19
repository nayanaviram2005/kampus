"""The student forum: raise a problem, vote, and when enough people agree it becomes the
college's to answer by a deadline. Scope decides who can see and vote; anonymity hides the
author from other students but not from moderators."""

import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import (
    Bed,
    BedAllotment,
    Block,
    Branch,
    ForumComment,
    ForumPost,
    ForumReport,
    ForumVote,
    Room,
    Staff,
    StaffRole,
    Student,
)
from app.notify import service as notify
from app.security.principal import Principal

CATEGORIES = ("general", "hostel", "mess", "academics", "transport", "facilities", "fees", "safety")
THRESHOLD = {"college": 25, "hostel": 10, "branch": 10, "year": 10}  # votes that force a reply
REPLY_WITHIN = timedelta(hours=72)
POSTS_PER_DAY = 3
MODERATORS = ("admin", "super_admin")
RESPONDERS = ("admin", "super_admin", "principal", "warden", "hod")


class ForumError(eng.EngineError):
    pass


# ------------------------------------------------------------ who may see what


def my_scopes(session: Session, student: Student) -> set[tuple[str, int | None]]:
    out: set[tuple[str, int | None]] = {("college", None), ("branch", student.branch_id)}
    out.add(("year", int(student.registration_no[:2])))
    hostel = session.scalar(
        select(Block.hostel_id)
        .join(Room, Room.block_id == Block.id)
        .join(Bed, Bed.room_id == Room.id)
        .join(BedAllotment, BedAllotment.bed_id == Bed.id)
        .where(BedAllotment.student_id == student.id, BedAllotment.to_date.is_(None))
    )
    if hostel:
        out.add(("hostel", hostel))
    return out


def _scope_clause(scopes: set[tuple[str, int | None]]):
    return or_(
        *[
            (ForumPost.scope == sc)
            if sid is None
            else ((ForumPost.scope == sc) & (ForumPost.scope_id == sid))
            for sc, sid in scopes
        ]
    )


def _staff_scopes(session: Session, who: Principal) -> list:
    """Posts a staff member is responsible for: everything for admin/principal; a warden's own
    hostel; an HoD's own department's branches."""
    if who.has_role("admin", "super_admin", "principal", "vice_principal"):
        return [ForumPost.id.is_not(None)]
    clauses = []
    for s in who.scopes:
        if s.role == "warden" and s.hostel_id:
            clauses.append((ForumPost.scope == "hostel") & (ForumPost.scope_id == s.hostel_id))
        if s.role == "hod" and s.department_id:
            ids = list(
                session.scalars(select(Branch.id).where(Branch.department_id == s.department_id))
            )
            clauses.append((ForumPost.scope == "branch") & ForumPost.scope_id.in_(ids or [-1]))
    return clauses


def _can_see(session: Session, who: Principal, post: ForumPost) -> bool:
    if post.status in ("hidden",) and not who.has_role(*MODERATORS):
        return who.kind == "student" and post.author_student_id == who.id
    if who.kind == "student":
        s = session.get(Student, who.id)
        return (post.scope, post.scope_id) in my_scopes(session, s)
    if who.has_role(*MODERATORS, "principal", "vice_principal"):
        return True
    return (
        bool(
            session.scalar(
                select(ForumPost.id).where(
                    ForumPost.id == post.id, or_(*_staff_scopes(session, who))
                )
            )
        )
        if _staff_scopes(session, who)
        else False
    )


# ------------------------------------------------------------ views


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2}


def _view(
    session: Session, who: Principal, p: ForumPost, voted: set[int], counts: dict[int, int]
) -> dict:
    mod = who.kind == "staff" and who.has_role(*MODERATORS)
    mine = who.kind == "student" and p.author_student_id == who.id
    author = None
    if mod or mine or not p.anonymous:
        a = session.get(Student, p.author_student_id)
        author = a.full_name if a else None
    return {
        "id": p.id,
        "title": p.title,
        "body": p.body,
        "category": p.category,
        "scope": p.scope,
        "scope_id": p.scope_id,
        "status": p.status,
        "votes": p.votes,
        "threshold": THRESHOLD[p.scope],
        "anonymous": p.anonymous,
        "author": author if (mod or mine or not p.anonymous) else None,
        "mine": mine,
        "voted": p.id in voted,
        "comments": counts.get(p.id, 0),
        "created_at": p.created_at.isoformat(),
        "reply_due_at": p.reply_due_at.isoformat() if p.reply_due_at else None,
        "official_reply": p.official_reply,
        "replied_at": p.replied_at.isoformat() if p.replied_at else None,
        "hidden_reason": p.hidden_reason if (mod or mine) else None,
        "merged_into_id": p.merged_into_id,
    }


def listing(
    session: Session,
    who: Principal,
    *,
    sort: str = "top",
    status: str | None = None,
    scope: str | None = None,
    limit: int = 40,
    offset: int = 0,
) -> list[dict]:
    stmt = select(ForumPost)
    if who.kind == "student":
        s = session.get(Student, who.id)
        stmt = stmt.where(_scope_clause(my_scopes(session, s)))
        stmt = stmt.where(ForumPost.status.not_in(("hidden", "merged")))
    else:
        clauses = _staff_scopes(session, who)
        if not clauses:
            return []
        stmt = stmt.where(or_(*clauses))
        if not who.has_role(*MODERATORS):
            stmt = stmt.where(ForumPost.status.not_in(("hidden",)))
    if status:
        stmt = stmt.where(ForumPost.status == status)
    if scope:
        stmt = stmt.where(ForumPost.scope == scope)
    order = (
        (ForumPost.votes.desc(), ForumPost.id.desc()) if sort == "top" else (ForumPost.id.desc(),)
    )
    posts = session.scalars(stmt.order_by(*order).limit(limit).offset(offset)).all()
    ids = [p.id for p in posts]
    voted = set(
        session.scalars(
            select(ForumVote.post_id).where(
                ForumVote.student_id == (who.id if who.kind == "student" else -1),
                ForumVote.post_id.in_(ids or [-1]),
            )
        )
    )
    counts = dict(
        session.execute(
            select(ForumComment.post_id, func.count())
            .where(ForumComment.post_id.in_(ids or [-1]), ForumComment.hidden.is_(False))
            .group_by(ForumComment.post_id)
        ).all()
    )
    return [_view(session, who, p, voted, counts) for p in posts]


def detail(session: Session, who: Principal, post_id: int) -> dict:
    p = session.get(ForumPost, post_id)
    if p is None or not _can_see(session, who, p):
        raise eng.NotAllowed("not found")
    items = listing_one(session, who, p)
    comments = session.scalars(
        select(ForumComment).where(ForumComment.post_id == p.id).order_by(ForumComment.id)
    ).all()
    mod = who.kind == "staff" and who.has_role(*MODERATORS)
    out_c = []
    for c in comments:
        if c.hidden and not mod:
            continue
        name = None
        if c.author_staff_id:
            st = session.get(Staff, c.author_staff_id)
            name = f"{st.full_name} ({st.designation})" if st else "College"
        elif mod or not c.anonymous or (who.kind == "student" and c.author_student_id == who.id):
            name = session.get(Student, c.author_student_id).full_name
        out_c.append(
            {
                "id": c.id,
                "body": c.body,
                "author": name,
                "staff": bool(c.author_staff_id),
                "anonymous": c.anonymous,
                "hidden": c.hidden,
                "at": c.created_at.isoformat(),
            }
        )
    return {**items, "comment_list": out_c}


def listing_one(session: Session, who: Principal, p: ForumPost) -> dict:
    voted = set(
        session.scalars(
            select(ForumVote.post_id).where(
                ForumVote.post_id == p.id,
                ForumVote.student_id == (who.id if who.kind == "student" else -1),
            )
        )
    )
    n = session.scalar(
        select(func.count())
        .select_from(ForumComment)
        .where(ForumComment.post_id == p.id, ForumComment.hidden.is_(False))
    )
    return _view(session, who, p, voted, {p.id: n or 0})


def similar(session: Session, who: Principal, title: str, limit: int = 3) -> list[dict]:
    """Before posting: has someone already raised this? Cheap word overlap, no search engine."""
    s = session.get(Student, who.id)
    want = _words(title)
    if not want:
        return []
    posts = session.scalars(
        select(ForumPost)
        .where(
            _scope_clause(my_scopes(session, s)),
            ForumPost.status.in_(("open", "escalated", "answered")),
        )
        .order_by(ForumPost.id.desc())
        .limit(200)
    ).all()
    scored = []
    for p in posts:
        have = _words(p.title + " " + p.body)
        score = len(want & have) / len(want)
        if score >= 0.5:
            scored.append((score, p))
    scored.sort(key=lambda t: (-t[0], -t[1].votes))
    return [
        {"id": p.id, "title": p.title, "votes": p.votes, "status": p.status}
        for _, p in scored[:limit]
    ]


# ------------------------------------------------------------ writing


def create_post(
    session: Session,
    who: Principal,
    *,
    title: str,
    body: str,
    category: str,
    scope: str,
    anonymous: bool,
    now: datetime | None = None,
) -> ForumPost:
    if who.kind != "student":
        raise eng.NotAllowed("only students post here")
    s = session.get(Student, who.id)
    if s.academic_status in ("suspended", "dropped"):
        raise ForumError("posting is not available for your academic status")
    title, body = (title or "").strip(), (body or "").strip()
    if not 8 <= len(title) <= 140 or not 15 <= len(body) <= 2000:
        raise ForumError("give a clear title (8+ characters) and explain it (15+ characters)")
    if category not in CATEGORIES:
        raise ForumError(f"category must be one of {list(CATEGORIES)}")
    mine = {sc: sid for sc, sid in my_scopes(session, s)}
    if scope not in mine:
        raise ForumError("you can only post to a group you belong to")
    now = now or datetime.now(UTC)
    recent = session.scalar(
        select(func.count())
        .select_from(ForumPost)
        .where(ForumPost.author_student_id == s.id, ForumPost.created_at > now - timedelta(days=1))
    )
    if (recent or 0) >= POSTS_PER_DAY:
        raise ForumError(
            f"you can start {POSTS_PER_DAY} posts a day; vote on an existing one instead"
        )
    p = ForumPost(
        author_student_id=s.id,
        anonymous=anonymous,
        title=title,
        body=body,
        category=category,
        scope=scope,
        scope_id=mine[scope],
    )
    session.add(p)
    session.flush()
    return p


def _escalate(session: Session, p: ForumPost, now: datetime) -> None:
    p.status, p.escalated_at, p.reply_due_at = "escalated", now, now + REPLY_WITHIN
    ids: set[int] = set(
        session.scalars(
            select(StaffRole.staff_id).where(StaffRole.role.in_(("admin", "principal")))
        )
    )
    if p.scope == "hostel":
        ids |= set(
            session.scalars(
                select(StaffRole.staff_id).where(
                    StaffRole.role == "warden", StaffRole.hostel_id == p.scope_id
                )
            )
        )
    if p.scope == "branch":
        dept = session.scalar(select(Branch.department_id).where(Branch.id == p.scope_id))
        ids |= set(
            session.scalars(
                select(StaffRole.staff_id).where(
                    StaffRole.role == "hod", StaffRole.department_id == dept
                )
            )
        )
    for sid in sorted(ids):
        notify.enqueue(
            session,
            ("staff", sid),
            "forum.escalated",
            {"votes": p.votes, "title": p.title[:80]},
            dedupe=f"forum:{p.id}:esc:{sid}",
            now=now,
        )
    audit.record(
        session,
        actor_kind="system",
        actor_key="forum",
        action="forum.escalate",
        object_type="forum_post",
        object_id=p.id,
        detail={"votes": p.votes},
    )


def toggle_vote(
    session: Session, who: Principal, post_id: int, now: datetime | None = None
) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("only students vote")
    now = now or datetime.now(UTC)
    p = session.get(ForumPost, post_id, with_for_update=True)
    if p is None or not _can_see(session, who, p) or p.status in ("hidden", "merged"):
        raise eng.NotAllowed("not found")
    if p.author_student_id == who.id:
        raise ForumError("your own post already counts as one voice")
    v = session.get(ForumVote, (p.id, who.id))
    if v:
        session.delete(v)
        p.votes = max(0, p.votes - 1)
        voted = False
    else:
        session.add(ForumVote(post_id=p.id, student_id=who.id, at=now))
        p.votes += 1
        voted = True
    if p.status == "open" and p.votes >= THRESHOLD[p.scope]:
        _escalate(session, p, now)
    session.flush()
    return {"votes": p.votes, "voted": voted, "status": p.status}


def comment(
    session: Session, who: Principal, post_id: int, body: str, anonymous: bool
) -> ForumComment:
    p = session.get(ForumPost, post_id)
    if p is None or not _can_see(session, who, p) or p.status in ("hidden", "merged"):
        raise eng.NotAllowed("not found")
    body = (body or "").strip()
    if not 2 <= len(body) <= 1000:
        raise ForumError("write 2 to 1000 characters")
    c = ForumComment(post_id=p.id, body=body, anonymous=anonymous and who.kind == "student")
    if who.kind == "student":
        c.author_student_id = who.id
    elif who.has_role(*RESPONDERS):
        c.author_staff_id = who.id
    else:
        raise eng.NotAllowed("not allowed")
    session.add(c)
    session.flush()
    return c


def reply(session: Session, who: Principal, post_id: int, text: str) -> ForumPost:
    """The college's official answer. Closes the clock; the author may still reopen."""
    p = session.get(ForumPost, post_id)
    if p is None or not _can_see(session, who, p) or not who.has_role(*RESPONDERS):
        raise eng.NotAllowed("not found")
    text = (text or "").strip()
    if not 10 <= len(text) <= 2000:
        raise ForumError("an official reply needs 10 to 2000 characters")
    p.official_reply, p.replied_by_staff_id, p.replied_at = text, who.id, datetime.now(UTC)
    p.status = "answered"
    audit.record(
        session,
        actor_kind="staff",
        actor_key=who.key,
        action="forum.reply",
        object_type="forum_post",
        object_id=p.id,
    )
    stamp = f"{p.replied_at:%H%M%S%f}"
    notify.enqueue(
        session,
        ("student", p.author_student_id),
        "forum.reply",
        {"title": p.title[:80]},
        dedupe=f"forum:{p.id}:reply:{stamp}",
    )
    session.flush()
    return p


def set_resolved(session: Session, who: Principal, post_id: int, resolved: bool) -> ForumPost:
    p = session.get(ForumPost, post_id)
    if p is None or who.kind != "student" or p.author_student_id != who.id:
        raise eng.NotAllowed("not found")
    p.status = "resolved" if resolved else ("answered" if p.official_reply else "open")
    session.flush()
    return p


def report(
    session: Session, who: Principal, post_id: int, reason: str, comment_id: int | None
) -> None:
    p = session.get(ForumPost, post_id)
    if p is None or who.kind != "student" or not _can_see(session, who, p):
        raise eng.NotAllowed("not found")
    reason = (reason or "").strip()
    if not 3 <= len(reason) <= 200:
        raise ForumError("say what is wrong (3 to 200 characters)")
    exists = session.scalar(
        select(ForumReport.id).where(
            ForumReport.post_id == p.id,
            ForumReport.reporter_student_id == who.id,
            ForumReport.comment_id.is_(comment_id)
            if comment_id is None
            else ForumReport.comment_id == comment_id,
        )
    )
    if exists:
        return
    session.add(
        ForumReport(
            post_id=p.id,
            comment_id=comment_id,
            reporter_student_id=who.id,
            reason=reason,
            at=datetime.now(UTC),
        )
    )
    session.flush()


def reports(session: Session, who: Principal) -> list[dict]:
    if not who.has_role(*MODERATORS):
        raise eng.NotAllowed("moderators only")
    rows = session.scalars(
        select(ForumReport).where(ForumReport.resolved.is_(False)).order_by(ForumReport.id)
    ).all()
    out = []
    for r in rows:
        p = session.get(ForumPost, r.post_id)
        out.append(
            {
                "id": r.id,
                "post_id": p.id,
                "post_title": p.title,
                "comment_id": r.comment_id,
                "reason": r.reason,
                "status": p.status,
            }
        )
    return out


def moderate(
    session: Session,
    who: Principal,
    post_id: int,
    action: str,
    *,
    reason: str = "",
    into: int | None = None,
    comment_id: int | None = None,
) -> dict:
    if not who.has_role(*MODERATORS):
        raise eng.NotAllowed("moderators only")
    p = session.get(ForumPost, post_id)
    if p is None:
        raise eng.NotAllowed("not found")
    reason = (reason or "").strip()
    if action in ("hide", "merge", "hide_comment") and len(reason) < 3:
        raise ForumError("moderation needs a reason")
    if action == "hide":
        p.status, p.hidden_reason = "hidden", reason
        notify.enqueue(
            session,
            ("student", p.author_student_id),
            "forum.hidden",
            {"reason": reason[:120]},
            dedupe=f"forum:{p.id}:hidden",
        )
    elif action == "unhide":
        p.status, p.hidden_reason = ("answered" if p.official_reply else "open"), None
    elif action == "hide_comment":
        c = session.get(ForumComment, comment_id or -1)
        if c is None or c.post_id != p.id:
            raise ForumError("no such comment")
        c.hidden = True
    elif action == "merge":
        target = session.get(ForumPost, into or -1)
        if target is None or target.id == p.id or target.status in ("hidden", "merged"):
            raise ForumError("choose another open post to merge into")
        have = set(
            session.scalars(select(ForumVote.student_id).where(ForumVote.post_id == target.id))
        )
        for v in session.scalars(select(ForumVote).where(ForumVote.post_id == p.id)).all():
            if v.student_id not in have and v.student_id != target.author_student_id:
                session.add(ForumVote(post_id=target.id, student_id=v.student_id, at=v.at))
                target.votes += 1
        if p.author_student_id not in have and p.author_student_id != target.author_student_id:
            session.add(
                ForumVote(post_id=target.id, student_id=p.author_student_id, at=datetime.now(UTC))
            )
            target.votes += 1
        p.status, p.merged_into_id = "merged", target.id
        if target.status == "open" and target.votes >= THRESHOLD[target.scope]:
            _escalate(session, target, datetime.now(UTC))
    else:
        raise ForumError("unknown action")
    for r in session.scalars(select(ForumReport).where(ForumReport.post_id == p.id)):
        r.resolved = True
    audit.record(
        session,
        actor_kind="staff",
        actor_key=who.key,
        action=f"forum.{action}",
        object_type="forum_post",
        object_id=p.id,
        detail={"reason": reason},
    )
    session.flush()
    return {"id": p.id, "status": p.status}


def overdue_replies(session: Session, now: datetime | None = None) -> int:
    """Escalated posts nobody has answered by the deadline: tell the Principal's office again."""
    now = now or datetime.now(UTC)
    n = 0
    for p in session.scalars(
        select(ForumPost).where(ForumPost.status == "escalated", ForumPost.reply_due_at < now)
    ).all():
        ids = set(
            session.scalars(
                select(StaffRole.staff_id).where(StaffRole.role.in_(("principal", "super_admin")))
            )
        )
        for sid in sorted(ids):
            n += notify.enqueue(
                session,
                ("staff", sid),
                "request.escalated",
                {"reference": f"forum #{p.id}"},
                dedupe=f"forum:{p.id}:overdue:{sid}",
                now=now,
            )
    return n
