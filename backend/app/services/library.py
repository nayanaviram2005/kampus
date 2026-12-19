# ruff: noqa: E501, E741
"""The library: search, issue and return, renewals, holds, fines."""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Book, BookHold, Loan, Student
from app.notify import service as notify
from app.security.principal import Principal

LOAN_DAYS, MAX_LOANS, FINE_PER_DAY, MAX_RENEWALS = 14, 3, 2, 1


class LibraryError(eng.EngineError):
    pass


def _may_run(who: Principal) -> bool:
    return who.kind == "staff" and who.has_role("librarian", "admin", "super_admin")


def fine_of(loan: Loan, today: date | None = None) -> int:
    end = loan.returned_on or (today or date.today())
    return max(0, (end - loan.due_on).days) * FINE_PER_DAY


def _out(session: Session, book_id: int) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(Loan)
            .where(Loan.book_id == book_id, Loan.returned_on.is_(None))
        )
        or 0
    )


def _bdict(session: Session, b: Book, who: Principal) -> dict:
    avail = b.copies - _out(session, b.id)
    d = {
        "id": b.id,
        "title": b.title,
        "author": b.author,
        "isbn": b.isbn,
        "shelf": b.shelf,
        "copies": b.copies,
        "available": max(0, avail),
    }
    if who.kind == "student":
        d["held"] = session.get(BookHold, (b.id, who.id)) is not None
    return d


def search(session: Session, who: Principal, q: str = "") -> list[dict]:
    stmt = select(Book).order_by(Book.title).limit(40)
    q = q.strip()
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            or_(Book.title.ilike(like), Book.author.ilike(like), Book.isbn.ilike(like))
        )
    return [_bdict(session, b, who) for b in session.scalars(stmt)]


def add_book(
    session: Session,
    who: Principal,
    *,
    title: str,
    author: str,
    copies: int,
    isbn: str | None,
    shelf: str | None,
) -> Book:
    if not _may_run(who):
        raise eng.NotAllowed("not allowed")
    if (
        not 2 <= len(title.strip()) <= 200
        or not 2 <= len(author.strip()) <= 120
        or not 1 <= copies <= 200
    ):
        raise LibraryError("give a title, an author and the number of copies")
    b = Book(
        title=title.strip(),
        author=author.strip(),
        copies=copies,
        isbn=(isbn or "").strip() or None,
        shelf=(shelf or "").strip() or None,
    )
    session.add(b)
    session.flush()
    return b


def issue(
    session: Session,
    who: Principal,
    *,
    registration_no: str,
    book_id: int,
    today: date | None = None,
) -> Loan:
    if not _may_run(who):
        raise eng.NotAllowed("not allowed")
    today = today or date.today()
    s = session.scalar(select(Student).where(Student.registration_no == registration_no.strip()))
    b = session.get(Book, book_id, with_for_update=True)
    if s is None or b is None:
        raise LibraryError("student or book not found")
    if s.academic_status != "active":
        raise LibraryError("only active students can borrow")
    mine = session.scalars(
        select(Loan).where(Loan.student_id == s.id, Loan.returned_on.is_(None))
    ).all()
    if len(mine) >= MAX_LOANS:
        raise LibraryError(f"{s.full_name} already has {MAX_LOANS} books")
    if any(l.due_on < today for l in mine) or any(
        fine_of(l, today) and not l.fine_paid
        for l in session.scalars(
            select(Loan).where(Loan.student_id == s.id, Loan.returned_on.is_not(None))
        )
    ):
        raise LibraryError("clear overdue books and fines before borrowing more")
    avail = b.copies - _out(session, b.id)
    holder = session.scalar(
        select(BookHold.student_id).where(BookHold.book_id == b.id).order_by(BookHold.at).limit(1)
    )
    if avail <= 0 or (
        holder is not None
        and holder != s.id
        and avail
        <= session.scalar(
            select(func.count()).select_from(BookHold).where(BookHold.book_id == b.id)
        )
    ):
        raise LibraryError("no copy is free for this student")
    hold = session.get(BookHold, (b.id, s.id))
    if hold:
        session.delete(hold)
    loan = Loan(
        book_id=b.id, student_id=s.id, issued_on=today, due_on=today + timedelta(days=LOAN_DAYS)
    )
    session.add(loan)
    audit.record(session, actor_kind="staff", actor_key=who.key, action="library.issue", object_type="book", object_id=b.id, detail={"student": s.registration_no})  # fmt: skip
    session.flush()
    return loan


def return_book(session: Session, who: Principal, loan_id: int, today: date | None = None) -> dict:
    if not _may_run(who):
        raise eng.NotAllowed("not allowed")
    loan = session.get(Loan, loan_id)
    if loan is None or loan.returned_on is not None:
        raise LibraryError("no such open loan")
    loan.returned_on = today or date.today()
    fine = fine_of(loan)
    if fine == 0:
        loan.fine_paid = True
    first = session.scalar(
        select(BookHold).where(BookHold.book_id == loan.book_id).order_by(BookHold.at).limit(1)
    )
    if first is not None:
        b = session.get(Book, loan.book_id)
        notify.enqueue(session, ("student", first.student_id), "library.hold_ready", {"title": b.title[:80]}, dedupe=f"hold:{b.id}:{first.student_id}:{loan.id}")  # fmt: skip
    session.flush()
    return {"fine": fine}


def pay_fine(session: Session, who: Principal, loan_id: int) -> None:
    if not _may_run(who):
        raise eng.NotAllowed("not allowed")
    loan = session.get(Loan, loan_id)
    if loan is None or loan.returned_on is None:
        raise LibraryError("return the book first")
    loan.fine_paid = True
    audit.record(session, actor_kind="staff", actor_key=who.key, action="library.fine_paid", object_type="loan", object_id=loan.id, detail={"fine": fine_of(loan)})  # fmt: skip
    session.flush()


def renew(session: Session, who: Principal, loan_id: int, today: date | None = None) -> Loan:
    loan = session.get(Loan, loan_id)
    if (
        who.kind != "student"
        or loan is None
        or loan.student_id != who.id
        or loan.returned_on is not None
    ):
        raise eng.NotAllowed("not found")
    today = today or date.today()
    if loan.due_on < today:
        raise LibraryError("it is overdue; return it at the library")
    if loan.renewals >= MAX_RENEWALS:
        raise LibraryError("this book was already renewed once")
    if session.scalar(select(BookHold.student_id).where(BookHold.book_id == loan.book_id).limit(1)):
        raise LibraryError("someone is waiting for this book")
    loan.due_on, loan.renewals = loan.due_on + timedelta(days=LOAN_DAYS), loan.renewals + 1
    session.flush()
    return loan


def hold(session: Session, who: Principal, book_id: int, on: bool = True) -> None:
    b = session.get(Book, book_id)
    if who.kind != "student" or b is None:
        raise eng.NotAllowed("not found")
    row = session.get(BookHold, (book_id, who.id))
    if on and row is None:
        if b.copies - _out(session, b.id) > 0:
            raise LibraryError("a copy is on the shelf; ask at the desk")
        session.add(BookHold(book_id=book_id, student_id=who.id, at=datetime.now(UTC)))
    elif not on and row is not None:
        session.delete(row)
    session.flush()


def _ldict(session: Session, l: Loan, today: date) -> dict:
    b = session.get(Book, l.book_id)
    return {"id": l.id, "title": b.title, "author": b.author, "issued_on": l.issued_on.isoformat(), "due_on": l.due_on.isoformat(),
            "returned_on": l.returned_on.isoformat() if l.returned_on else None, "overdue": l.returned_on is None and l.due_on < today,
            "fine": fine_of(l, today), "fine_paid": l.fine_paid, "can_renew": l.returned_on is None and l.due_on >= today and l.renewals < MAX_RENEWALS}  # fmt: skip


def my_library(session: Session, who: Principal) -> dict:
    if who.kind != "student":
        raise eng.NotAllowed("students only")
    today = date.today()
    loans = session.scalars(
        select(Loan).where(Loan.student_id == who.id).order_by(Loan.id.desc()).limit(40)
    ).all()
    items = [_ldict(session, l, today) for l in loans]
    holds = [
        {"book_id": h.book_id, "title": session.get(Book, h.book_id).title}
        for h in session.scalars(select(BookHold).where(BookHold.student_id == who.id))
    ]
    return {"loans": items, "holds": holds, "fines_due": sum(i["fine"] for i in items if not i["fine_paid"]),
            "limits": {"loans": MAX_LOANS, "days": LOAN_DAYS, "fine_per_day": FINE_PER_DAY}}  # fmt: skip


def desk(session: Session, who: Principal, registration_no: str) -> dict:
    if not _may_run(who):
        raise eng.NotAllowed("not allowed")
    s = session.scalar(select(Student).where(Student.registration_no == registration_no.strip()))
    if s is None:
        raise LibraryError("no such student")
    today = date.today()
    loans = session.scalars(
        select(Loan).where(Loan.student_id == s.id).order_by(Loan.id.desc()).limit(30)
    ).all()
    items = [_ldict(session, l, today) for l in loans]
    return {
        "student": s.full_name,
        "registration_no": s.registration_no,
        "loans": items,
        "fines_due": sum(i["fine"] for i in items if not i["fine_paid"]),
    }
