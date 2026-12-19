"""Demo subjects, teachers, a few weeks of attendance, marks and clubs, for the dev database."""

import random
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AttendanceMark,
    ClassSession,
    Club,
    ClubLeader,
    Component,
    Credential,
    Mark,
    Section,
    Staff,
    StaffRole,
    Student,
    Subject,
    Teaching,
)

SUBJECTS = [
    ("MA101", "Engineering Mathematics"),
    ("PH101", "Engineering Physics"),
    ("CS101", "Programming Fundamentals"),
    ("EE101", "Basic Electrical Engineering"),
]
CLUBS = [
    ("Coding Club", "technical", "Weekly contests, projects and interview practice."),
    ("Dramatics Society", "cultural", "Street plays, stage plays and the annual fest."),
    ("Music Club", "cultural", "Bands, choir and open-mic nights."),
    ("Robotics Club", "technical", "Build and compete: line followers to drones."),
    ("NSS Unit", "service", "Blood donation, cleanliness drives and village camps."),
]


def seed_academics(session: Session, student: Student | None) -> dict:
    """Idempotent. Gives the demo hosteller's section teachers, classes and a club leader."""
    out: dict = {}
    if student is None or student.section_id is None:
        return out
    sec = session.get(Section, student.section_id)
    faculty = session.scalars(
        select(Staff).join(StaffRole)
        .where(StaffRole.role == "faculty", StaffRole.department_id.is_not(None))
        .where(Staff.department_id == student.branch.department_id)
        .where(~Staff.id.in_(select(StaffRole.staff_id).where(StaffRole.role == "hod")))
        .order_by(Staff.id).limit(4)
    ).all()  # fmt: skip
    if not faculty:
        return out
    out["faculty"] = faculty[0].staff_code
    rng = random.Random(7)
    roll = session.scalars(select(Student).where(Student.section_id == sec.id)).all()
    for i, (code, name) in enumerate(SUBJECTS):
        sub = session.scalar(
            select(Subject).where(Subject.branch_id == sec.branch_id, Subject.code == code)
        )
        if sub is None:
            sub = Subject(code=code, name=name, branch_id=sec.branch_id, semester=1, credits=3)
            session.add(sub)
            session.flush()
        t = session.scalar(
            select(Teaching).where(Teaching.subject_id == sub.id, Teaching.section_id == sec.id)
        )
        if t is not None:
            continue
        t = Teaching(subject_id=sub.id, section_id=sec.id, term="current",
                     faculty_staff_id=faculty[i % len(faculty)].id)  # fmt: skip
        session.add(t)
        session.flush()
        day, made = date.today() - timedelta(days=1), 0
        while made < 12:
            if day.weekday() < 6:
                cs = ClassSession(teaching_id=t.id, day=day, period=1 + i,
                                  logged_by_staff_id=t.faculty_staff_id)  # fmt: skip
                session.add(cs)
                session.flush()
                for s in roll:
                    bad = s.id == student.id and i == 0  # the demo student is short in one subject
                    st = "A" if rng.random() < (0.4 if bad else 0.08) else "P"
                    session.add(AttendanceMark(session_id=cs.id, student_id=s.id, status=st))
                made += 1
            day -= timedelta(days=1)
        for nm, kind, mx in (("Internal 1", "internal", 20), ("Internal 2", "internal", 20)):
            c = Component(teaching_id=t.id, name=nm, kind=kind, max_marks=mx,
                          status="published" if nm == "Internal 1" else "draft")  # fmt: skip
            session.add(c)
            session.flush()
            if nm == "Internal 1":
                for s in roll:
                    session.add(Mark(component_id=c.id, student_id=s.id,
                                     marks=round(rng.uniform(8, 19), 1)))  # fmt: skip
    for name, cat, desc in CLUBS:
        if session.scalar(select(Club.id).where(Club.name == name)) is None:
            session.add(Club(name=name, category=cat, description=desc))
    session.flush()
    club = session.scalar(select(Club).where(Club.name == "Coding Club"))
    leader = session.scalars(
        select(Student).where(Student.id != student.id, Student.academic_status == "active")
        .order_by(Student.registration_no).limit(1)
    ).first()  # fmt: skip
    admin = session.scalars(
        select(Staff).join(StaffRole).where(StaffRole.role == "admin").order_by(Staff.id).limit(1)
    ).first()  # fmt: skip
    if leader and admin and session.get(ClubLeader, (club.id, leader.id)) is None:
        from datetime import UTC, datetime

        session.add(ClubLeader(club_id=club.id, student_id=leader.id,
                               assigned_by_staff_id=admin.id, at=datetime.now(UTC)))  # fmt: skip
    if leader:
        out["club_leader"] = leader.registration_no
    out.update(seed_life(session, student))
    return out


def seed_academic_demo(session: Session, accounts: dict[str, str]) -> list[tuple[str, str]]:
    """Seed the above and give the faculty member and the club leader demo logins."""
    from app.seed.demo import DEMO_PASSWORD  # noqa: PLC0415
    from app.services.auth import create_credential  # noqa: PLC0415

    reg = accounts.get("student (hosteller)")
    student = session.scalar(select(Student).where(Student.registration_no == reg)) if reg else None
    found = seed_academics(session, student)
    extra: list[tuple[str, str]] = []
    if "faculty" in found:
        who = session.scalar(select(Staff).where(Staff.staff_code == found["faculty"]))
        create_credential(session, student=None, staff=who, password=DEMO_PASSWORD,
                          must_change=False)  # fmt: skip
        extra.append(("faculty", who.staff_code))
    if "club_leader" in found:
        who = session.scalar(select(Student).where(Student.registration_no == found["club_leader"]))
        if session.scalar(select(Credential.id).where(Credential.student_id == who.id)) is None:
            create_credential(session, student=who, staff=None, password=DEMO_PASSWORD,
                              must_change=False)  # fmt: skip
        extra.append(("student (club leader)", who.registration_no))
        pcode = accounts.get("proctor")
        pro = session.scalar(select(Staff).where(Staff.staff_code == pcode)) if pcode else None
        if pro is not None:  # so the demo leave request reaches a proctor who can log in
            who.proctor_id = pro.id
    from app.models import StaffRole as _SR  # noqa: PLC0415
    from app.services.mess import mess_of  # noqa: PLC0415

    mid = mess_of(session, student.id) if student else None
    mgr = (
        session.scalar(
            select(Staff).join(_SR).where(_SR.role == "mess_manager", _SR.mess_id == mid)
        )
        if mid
        else None
    )
    if (
        mgr is not None
        and session.scalar(select(Credential.id).where(Credential.staff_id == mgr.id)) is None
    ):
        create_credential(
            session, student=None, staff=mgr, password=DEMO_PASSWORD, must_change=False
        )
        extra.append(("mess manager", mgr.staff_code))
    clerk = session.scalars(
        select(Staff).join(_SR).where(_SR.role == "clerk").order_by(Staff.id.desc()).limit(1)
    ).first()
    if clerk is not None and not any(r.role == "librarian" for r in clerk.roles):
        clerk.roles.append(_SR(role="librarian"))
        session.flush()
        if session.scalar(select(Credential.id).where(Credential.staff_id == clerk.id)) is None:
            create_credential(
                session, student=None, staff=clerk, password=DEMO_PASSWORD, must_change=False
            )
        extra.append(("librarian", clerk.staff_code))
    extra += seed_section_logins(session)
    return extra


def seed_section_logins(session: Session) -> list[tuple[str, str]]:
    """One demo login for each new section, on staff who only teach."""
    from app.models import StaffRole as _SR  # noqa: PLC0415
    from app.seed.demo import DEMO_PASSWORD  # noqa: PLC0415
    from app.services.auth import create_credential  # noqa: PLC0415

    extra: list[tuple[str, str]] = []
    pool = list(
        session.scalars(
            select(Staff)
            .where(~Staff.roles.any(_SR.role.notin_(("faculty",))))
            .order_by(Staff.id.desc()).limit(12)
        )
    )
    for label, role in (
        ("exam cell", "exam_cell"), ("placement officer", "placement"),
        ("tech admin", "tech_admin"), ("health centre", "health"),
        ("estates officer", "estates"), ("stores officer", "stores"),
        ("hr officer", "hr_officer"), ("student affairs", "activities"),
        ("research cell", "research"), ("alumni cell", "alumni"),
    ):  # fmt: skip
        person = pool.pop(0) if pool else None
        if person is None:
            break
        person.roles.append(_SR(role=role))
        session.flush()
        create_credential(
            session, student=None, staff=person, password=DEMO_PASSWORD, must_change=False
        )
        extra.append((label, person.staff_code))
    return extra


def seed_life(session: Session, student: Student) -> dict:
    """Timetable, a class notice, an assignment, an exam, mess menu, books, a lost item, a drive."""
    from datetime import UTC, datetime  # noqa: PLC0415

    from app.models import (  # noqa: PLC0415
        Assignment,
        Book,
        ClassNotice,
        ExamPaper,
        ExamSchedule,
        Hostel,
        LostFound,
        MessMenu,
        Opportunity,
        TimetableSlot,
    )
    from app.services.mess import mess_of  # noqa: PLC0415

    out: dict = {}
    sec = session.get(Section, student.section_id)
    teachings = session.scalars(
        select(Teaching).where(Teaching.section_id == sec.id).order_by(Teaching.id)
    ).all()
    if not teachings or session.scalar(select(TimetableSlot.id).limit(1)) is not None:
        return out
    for i, t in enumerate(teachings):
        for wd in (0, 1, 2, 3, 4):
            session.add(TimetableSlot(teaching_id=t.id, weekday=wd, period=1 + (i + wd) % 4,
                                      room=f"LH-{101 + i}"))  # fmt: skip
    first = teachings[0]
    session.add(ClassNotice(teaching_id=first.id, kind="notice", title="Bring your calculators",
                            body="Class test next week on Unit 1.",
                            created_by_staff_id=first.faculty_staff_id))  # fmt: skip
    session.add(Assignment(teaching_id=first.id, title="Assignment 1: limits and continuity",
                           description="Solve the ten problems at the end of Chapter 2.",
                           due_at=datetime.now(UTC) + timedelta(days=6), max_marks=10,
                           created_by_staff_id=first.faculty_staff_id))  # fmt: skip
    admin = session.scalars(
        select(Staff).join(StaffRole).where(StaffRole.role == "admin").order_by(Staff.id).limit(1)
    ).first()  # fmt: skip
    exam = ExamSchedule(name="Mid-semester examination", kind="internal", branch_id=sec.branch_id,
                        semester=1, reg_closes=date.today() + timedelta(days=20),
                        min_attendance=75, status="open", created_by_staff_id=admin.id)  # fmt: skip
    session.add(exam)
    session.flush()
    for i, t in enumerate(teachings):
        session.add(ExamPaper(exam_id=exam.id, subject_id=t.subject_id,
                              day=date.today() + timedelta(days=25 + i), start="10:00",
                              minutes=120, venue="Exam Hall A"))  # fmt: skip
    mid = mess_of(session, student.id)
    if mid is not None:
        menu = {"breakfast": "Idli, sambar, chutney, tea", "lunch": "Rice, dal, mixed vegetable, curd",
                "snacks": "Tea and biscuits", "dinner": "Roti, paneer curry, rice, dal"}  # fmt: skip
        for wd in range(7):
            for meal, items in menu.items():
                session.add(MessMenu(mess_id=mid, weekday=wd, meal=meal, items=items))
    for title, author, copies in (
        ("Engineering Mathematics", "B. S. Grewal", 3),
        ("Concepts of Physics", "H. C. Verma", 2),
        ("Let Us C", "Yashavant Kanetkar", 4),
        ("Basic Electrical Engineering", "D. P. Kothari", 2),
    ):
        session.add(Book(title=title, author=author, copies=copies, shelf="A-12"))
    session.add(LostFound(kind="found", title="Blue water bottle", place="Library reading room",
                          day=date.today(), holding="With the librarian",
                          posted_by_staff_id=admin.id))  # fmt: skip
    session.add(Opportunity(kind="internship", company="Odisha Digital Labs",
                            title="Summer web development internship",
                            description="8 weeks, stipend Rs 8,000 a month. Basic HTML and Python.",
                            branch_codes=[], min_year=2,
                            deadline=datetime.now(UTC) + timedelta(days=15),
                            created_by_staff_id=admin.id))  # fmt: skip
    session.flush()
    _ = Hostel
    return out
