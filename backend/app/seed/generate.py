"""Deterministic synthetic campus: about 2,000 students, 150 staff, 5 hostels.

Everything is invented. Phone numbers start with 5 (no Indian mobile range does), e-mail
addresses use reserved .example domains, and names are drawn from generic pools, so no real
person can be matched. The same seed always produces the same campus.
"""

import random
from collections import defaultdict, deque
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.ids.academic import AcademicCalendar, academic_year_start
from app.ids.teacher import parse_teacher_id
from app.models import (
    Asset,
    Base,
    Bed,
    BedAllotment,
    Block,
    Branch,
    BusRoute,
    College,
    Department,
    Discipline,
    FeeHead,
    Gate,
    Guardian,
    Hostel,
    Mess,
    Programme,
    Room,
    Section,
    Staff,
    StaffRole,
    Student,
    StudentDue,
    StudentGuardian,
    StudentRestricted,
)  # fmt: skip
from app.reference.tables import COLLEGES, DISCIPLINES, HOME_COLLEGE_CODE, PROGRAMMES
from app.seed import names

DEPARTMENTS = [
    ("CSE", "Computer Science & Engineering"), ("IT", "Information Technology"),
    ("ECE", "Electronics & Communication Engineering"), ("EE", "Electrical Engineering"),
    ("ME", "Mechanical Engineering"), ("CE", "Civil Engineering"),
    ("MGMT", "Management Studies"), ("CA", "Computer Applications"),
    ("MATH", "Mathematics"), ("PHY", "Physics"), ("CHEM", "Chemistry"),
    ("ENG", "English & Humanities"),
]  # fmt: skip
BRANCHES = [  # code, name, department
    ("CSE", "Computer Science & Engineering", "CSE"), ("IT", "Information Technology", "IT"),
    ("ECE", "Electronics & Communication Engineering", "ECE"),
    ("EE", "Electrical Engineering", "EE"), ("ME", "Mechanical Engineering", "ME"),
    ("CE", "Civil Engineering", "CE"), ("MCA", "MCA", "CA"), ("MBA", "MBA", "MGMT"),
    ("MTCSE", "M.Tech (Computer Science)", "CSE"),
]  # fmt: skip
BTECH_BRANCH_WEIGHTS = {"CSE": 30, "IT": 14, "ECE": 20, "EE": 12, "ME": 14, "CE": 10}
FACULTY_PER_DEPT = {
    "CSE": 14, "IT": 10, "ECE": 12, "EE": 10, "ME": 10, "CE": 8,
    "MGMT": 6, "CA": 6, "MATH": 6, "PHY": 5, "CHEM": 5, "ENG": 4,
}  # fmt: skip
DEPT_DISCIPLINE = {"MGMT": "06", "CA": "05", "MATH": "09", "CHEM": "10", "PHY": "11", "ENG": "13"}
LEGACY_DISCIPLINE = {"CSE": "17", "IT": "17", "ECE": "18", "EE": "20", "ME": "20", "CE": "20"}
BPUT_ID_YEARS = [2008, 2009, 2010, 2011, 2012, 2015, 2018, 2020, 2021, 2022, 2024, 2025]
# name, gender, blocks, floors, rooms per floor, beds per room, gate, mess
HOSTELS = [
    ("Boys Hostel 1", "M", 2, 4, 12, 3, "Boys Hostel Gate", "Boys Mess"),
    ("Boys Hostel 2", "M", 2, 4, 12, 3, "Boys Hostel Gate", "Boys Mess"),
    ("Boys Hostel 3", "M", 2, 3, 12, 3, "Boys Hostel Gate", "Boys Mess"),
    ("Girls Hostel 1", "F", 2, 4, 10, 3, "Girls Hostel Gate", "Girls Mess"),
    ("Girls Hostel 2", "F", 1, 4, 10, 3, "Girls Hostel Gate", "Girls Mess"),
]  # fmt: skip
TECH_TRADES = {"electrician": 5, "plumber": 5, "carpenter": 3, "it": 4, "housekeeping": 6}
LOCALITIES = ["Patia", "Chandrasekharpur", "Jaydev Vihar", "Nayapalli", "Khandagiri", "Rasulgarh"]
CATEGORIES = ["General", "OBC", "SC", "ST", "EWS"]
CATEGORY_WEIGHTS = [45, 25, 15, 10, 5]
ACCESS_NEEDS = ["low vision", "hard of hearing", "uses a wheelchair", "dyslexia"]


def _phone(rng: random.Random) -> str:
    """Synthetic number: a leading 5 never occurs in real Indian mobile numbers."""
    return "5" + "".join(rng.choice("0123456789") for _ in range(9))


def _dob(rng: random.Random, year: int) -> date:
    return date(year, rng.randint(1, 12), rng.randint(1, 28))


def _first_name(rng: random.Random, gender: str) -> str:
    return rng.choice(names.FEMALE_FIRST if gender == "F" else names.MALE_FIRST)


def seed_reference(session: Session) -> None:
    for c in COLLEGES.values():
        session.add(College(code=c.code, name=c.name, city=c.city,
                            programmes_offered=sorted(c.programmes_offered or []) or None,
                            verified=c.verified))  # fmt: skip
    for p in PROGRAMMES.values():
        session.add(Programme(code=p.code, name=p.name, level=p.level, entry_type=p.entry_type,
                              total_years=p.total_years, entry_year=p.entry_year,
                              verified=p.verified))  # fmt: skip
    for d in DISCIPLINES.values():
        session.add(Discipline(code=d.code, name=d.name, kind=d.kind, verified=d.verified))
    session.flush()


class _Campus:
    """Handles to the structure rows the later steps attach to."""

    def __init__(self) -> None:
        self.departments: dict[str, Department] = {}
        self.branches: dict[str, Branch] = {}
        self.gates: dict[str, Gate] = {}
        self.messes: dict[str, Mess] = {}
        self.hostels: dict[str, Hostel] = {}
        self.free_beds: dict[str, deque[tuple[Bed, Hostel]]] = {"M": deque(), "F": deque()}
        self.fee_heads: dict[str, FeeHead] = {}
        self.teachers_by_dept: dict[str, list[Staff]] = defaultdict(list)


def _build_structure(session: Session, rng: random.Random) -> _Campus:
    c = _Campus()
    for code, name in DEPARTMENTS:
        c.departments[code] = Department(code=code, name=name)
    for code, name, dept in BRANCHES:
        c.branches[code] = Branch(code=code, name=name, department=c.departments[dept])
    for name, kind in (("Main Gate", "main"), ("Boys Hostel Gate", "hostel"),
                       ("Girls Hostel Gate", "hostel")):  # fmt: skip
        c.gates[name] = Gate(name=name, kind=kind)
    c.messes["Boys Mess"] = Mess(name="Boys Mess", capacity=900, vendor="Synthetic Caterers A")
    c.messes["Girls Mess"] = Mess(name="Girls Mess", capacity=450, vendor="Synthetic Caterers B")
    for code, name, applies in (("TUITION", "Tuition fee", "all"),
                                ("HOSTEL", "Hostel rent", "hostellers"),
                                ("MESS", "Mess charges", "mess")):  # fmt: skip
        c.fee_heads[code] = FeeHead(code=code, name=name, applies_to=applies)
    session.add_all([*c.departments.values(), *c.branches.values(), *c.gates.values(),
                     *c.messes.values(), *c.fee_heads.values()])  # fmt: skip
    session.flush()

    for idx, (name, gender, n_blocks, floors, per_floor, beds, gate, mess) in enumerate(HOSTELS, 1):
        hostel = Hostel(name=name, gender_scope=gender, gate=c.gates[gate], mess=c.messes[mess],
                        curfew_time=time(22, 0) if gender == "M" else time(21, 0))  # fmt: skip
        c.hostels[name] = hostel
        session.add(hostel)
        session.flush()
        for b in range(n_blocks):
            block = Block(hostel=hostel, name=chr(ord("A") + b), floors=floors)
            session.add(block)
            for floor in range(1, floors + 1):
                for n in range(1, per_floor + 1):
                    room = Room(block=block, floor=floor, number=f"{floor}{n:02d}", capacity=beds)
                    session.add(room)
                    tag = f"H{idx}-{block.name}{room.number}"
                    session.add_all([
                        Asset(tag=f"{tag}-FAN", asset_type="ceiling_fan", room=room,
                              status=rng.choices(["working", "faulty", "under_repair"], [92, 6, 2])[0]),
                        Asset(tag=f"{tag}-LIGHT", asset_type="tubelight", room=room,
                              status=rng.choices(["working", "faulty", "under_repair"], [94, 5, 1])[0]),
                    ])  # fmt: skip
                    for label in "ABC"[:beds]:
                        bed = Bed(room=room, label=label)
                        session.add(bed)
                        c.free_beds[gender].append((bed, hostel))
    session.flush()
    return c


def _teacher_id(rng: random.Random, dept: str, used: set[str], serials: dict) -> str:
    year = rng.choice(BPUT_ID_YEARS)
    if dept in DEPT_DISCIPLINE:
        code = DEPT_DISCIPLINE[dept]
    else:
        code = "01" if year >= 2019 else LEGACY_DISCIPLINE[dept]
    serials[(year, code)] += 1
    return f"T{year % 100:02d}{code}{HOME_COLLEGE_CODE}{serials[(year, code)]:02d}"


def _variant_2017_id(rng: random.Random, used: set[str]) -> str:
    while True:
        tid = f"T171{HOME_COLLEGE_CODE}{rng.randint(100, 999)}"
        t = parse_teacher_id(tid)
        if tid not in used and t.layout == "variant_2017" and not t.needs_confirmation:
            return tid


def _build_staff(session: Session, rng: random.Random, c: _Campus, today: date) -> None:
    used: set[str] = set()
    serials: dict = defaultdict(int)
    counters: dict[str, int] = defaultdict(int)

    def person(gender: str, dob_years: tuple[int, int]) -> dict:
        first = _first_name(rng, gender)
        last = rng.choice(names.SURNAMES)
        dob = _dob(rng, today.year - rng.randint(*dob_years))
        return {"full_name": f"{first} {last}", "gender": gender, "date_of_birth": dob,
                "mobile": _phone(rng),
                "preferred_language": rng.choices(["or", "en", "hi"], [55, 40, 5])[0]}  # fmt: skip

    def joining(dob: date) -> date:
        year = rng.randint(max(2005, dob.year + 24), 2025)
        return date(year, rng.choice([1, 7, 8]), rng.randint(1, 28))

    # --- teachers ---
    special_variant = 3
    special_transfer = 2
    first_female_eng: Staff | None = None
    for dept, count in FACULTY_PER_DEPT.items():
        for i in range(count):
            gender = rng.choices(["M", "F"], [65, 35])[0]
            is_dual_role = dept == "ENG" and i == count - 1
            if is_dual_role:
                gender = "F"  # this teacher also serves as a hostel warden (two roles)
            p = person(gender, (30, 62))
            if special_variant > 0 and dept in ("CSE", "ECE", "ME"):
                code = _variant_2017_id(rng, used)
                special_variant -= 1
            elif special_transfer > 0 and dept in ("MATH", "CHEM"):
                year = rng.choice([2015, 2020])
                code = f"T{year % 100:02d}{DEPT_DISCIPLINE[dept]}206{rng.randint(1, 9):02d}"
                special_transfer -= 1
            else:
                code = _teacher_id(rng, dept, used, serials)
                while code in used:
                    code = _teacher_id(rng, dept, used, serials)
            used.add(code)
            designation = "Professor" if i == 0 else rng.choices(
                ["Professor", "Associate Professor", "Assistant Professor", "Lecturer"],
                [10, 25, 55, 10])[0]  # fmt: skip
            s = Staff(
                staff_code=code, staff_kind="teacher", email=f"{code.lower()}@tat.example",
                department=c.departments[dept], designation=designation,
                joining_date=joining(p["date_of_birth"]),
                qualification=rng.choice(["Ph.D.", "M.Tech", "M.Tech", "MBA", "M.Sc."]),
                workload_cap=14, import_source="seed", **p,
            )  # fmt: skip
            # Role scopes are filled in after the flush, once department ids exist.
            s.roles.append(StaffRole(role="faculty"))
            if i == 0:
                s.roles.append(StaffRole(role="hod"))
            elif rng.random() < 0.6:
                s.roles.append(StaffRole(role="proctor"))
            c.teachers_by_dept[dept].append(s)
            if is_dual_role:
                first_female_eng = s
    session.add_all(t for ts in c.teachers_by_dept.values() for t in ts)
    session.flush()
    for ts in c.teachers_by_dept.values():
        hod = ts[0]
        for t in ts:
            for role in t.roles:
                role.department_id = t.department_id
            if t is not hod:
                t.reports_to_id = hod.id

    # --- non-teaching staff ---
    def non_teaching(prefix: str, designation: str, gender: str | None = None) -> Staff:
        counters[prefix] += 1
        code = f"TAT-{prefix}-{counters[prefix]:04d}"
        g = gender or rng.choice(["M", "F"])
        p = person(g, (26, 58))
        return Staff(staff_code=code, staff_kind="non_teaching", email=f"{code.lower()}@tat.example",
                     designation=designation, joining_date=joining(p["date_of_birth"]),
                     employment_type=rng.choice(["permanent", "permanent", "contract"]),
                     import_source="seed", **p)  # fmt: skip

    extra: list[Staff] = []
    for hostel in c.hostels.values():
        w = non_teaching("WRD", "Warden", hostel.gender_scope)
        w.roles.append(StaffRole(role="warden", hostel_id=hostel.id))
        w.two_factor_method = "sms_otp"
        extra.append(w)
    for gate in c.gates.values():
        for _ in range(4):
            g = non_teaching("GRD", "Security Guard", "M")
            g.roles.append(StaffRole(role="guard", gate_id=gate.id))
            extra.append(g)
    for trade, n in TECH_TRADES.items():
        for _ in range(n):
            t = non_teaching("TEC", "Technician", "M")
            t.roles.append(StaffRole(role="technician", trade=trade))
            extra.append(t)
    for prefix, designation, role, n in (("CLK", "Office Clerk", "clerk", 4),
                                         ("ACC", "Accounts Assistant", "accounts", 3),
                                         ("ADM", "Administrative Officer", "admin", 3),
                                         ("SUP", "System Administrator", "super_admin", 1),
                                         ("PRN", "Principal", "principal", 1),
                                         ("VPR", "Vice Principal", "vice_principal", 1),
                                         ("GRV", "Grievance Officer", "grievance", 1)):  # fmt: skip
        for _ in range(n):
            s = non_teaching(prefix, designation)
            s.roles.append(StaffRole(role=role))
            if role in ("admin", "super_admin"):
                s.two_factor_method = "sms_otp"
            extra.append(s)
    for mess in c.messes.values():
        m = non_teaching("MSM", "Mess Manager")
        m.roles.append(StaffRole(role="mess_manager", mess_id=mess.id))
        extra.append(m)
    session.add_all(extra)

    # One person with two roles: a faculty member who also warns the girls' hostel at night.
    if first_female_eng is not None:
        first_female_eng.roles.append(
            StaffRole(role="warden", hostel_id=c.hostels["Girls Hostel 2"].id)
        )
    session.flush()


def _cohorts(ay: int) -> list[tuple[str, int, int]]:
    cohorts = [("01", ay - k, 420) for k in range(4)]
    cohorts += [("21", ay - k, 40) for k in range(3)]
    for k in range(2):
        cohorts += [("05", ay - k, 30), ("06", ay - k, 35), ("07", ay - k, 30)]
    return cohorts


def _branch_for(rng: random.Random, programme: str) -> str:
    if programme in ("01", "21"):
        return rng.choices(list(BTECH_BRANCH_WEIGHTS), list(BTECH_BRANCH_WEIGHTS.values()))[0]
    return {"05": "MCA", "06": "MBA", "07": "MTCSE"}[programme]


def _build_students(
    session: Session, rng: random.Random, c: _Campus, ay: int, scale: float, today: date
) -> None:
    year_label = f"{ay}-{(ay + 1) % 100:02d}"
    plans = []
    for programme, adm_year, count in _cohorts(ay):
        n = max(1, round(count * scale))
        female_share = {"05": 0.45, "06": 0.5}.get(programme, 0.3)
        for serial in range(1, n + 1):
            plans.append({
                "programme": programme, "adm_year": adm_year, "serial": serial,
                "gender": "F" if rng.random() < female_share else "M",
                "branch": _branch_for(rng, programme),
            })  # fmt: skip

    # sections: at most 60 students each, per branch and intake year
    groups: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for p in plans:
        groups[(p["branch"], p["adm_year"])].append(p)
    for (branch, adm_year), members in groups.items():
        n_sections = -(-len(members) // 60)
        sections = [Section(branch=c.branches[branch], admission_year=adm_year,
                            label=chr(ord("A") + i)) for i in range(n_sections)]  # fmt: skip
        session.add_all(sections)
        for idx, p in enumerate(members):
            p["section"] = sections[idx % n_sections]
            p["roll"] = idx // n_sections + 1
    session.flush()

    students: list[Student] = []
    for p in plans:
        regno = f"{p['adm_year'] % 100:02d}{p['programme']}{HOME_COLLEGE_CODE}{p['serial']:03d}"
        gender, last = p["gender"], rng.choice(names.SURNAMES)
        first = _first_name(rng, gender)
        age = {"01": (18, 19), "21": (20, 21)}.get(p["programme"], (22, 25))
        branch = c.branches[p["branch"]]
        hosteller_rate = 0.5 if gender == "M" else 0.55
        hosteller = rng.random() < hosteller_rate and bool(c.free_beds[gender])
        district = rng.choice(names.DISTRICTS)
        s = Student(
            registration_no=regno, full_name=f"{first} {last}", gender=gender,
            date_of_birth=_dob(rng, p["adm_year"] - rng.randint(*age)),
            blood_group=rng.choices(names.BLOOD_GROUPS, names.BLOOD_WEIGHTS)[0],
            mobile=_phone(rng), alt_mobile=_phone(rng) if rng.random() < 0.15 else None,
            college_email=f"{regno}@students.example",
            personal_email=(f"{first}.{last}{rng.randint(1, 99)}@mail.example".lower()
                            if rng.random() < 0.6 else None),
            preferred_language=rng.choices(["or", "en", "hi"], [55, 40, 5])[0],
            device_type=rng.choices(["smartphone", "feature_phone", "shared"], [90, 6, 4])[0],
            accessibility_needs=rng.choice(ACCESS_NEEDS) if rng.random() < 0.015 else None,
            first_admission_date=date(p["adm_year"], rng.choice([7, 8, 8, 9]), rng.randint(1, 28)),
            admission_quota=("LEET" if p["programme"] == "21" else
                             rng.choice(["OJEE", "JEE Main", "Management", "TFW"])
                             if p["programme"] == "01" else
                             {"05": "OJEE-MCA", "06": "CMAT", "07": "GATE"}[p["programme"]]),
            branch=branch, section=p["section"], class_roll_no=p["roll"],
            academic_status=rng.choices(
                ["active", "detained", "suspended", "dropped"], [97, 1.5, 0.5, 1])[0],
            backlog_count=rng.choice([0, 0, 0, 0, 1, 2, 3]) if p["adm_year"] < ay else 0,
            cgpa=round(rng.uniform(5.5, 9.5), 2) if p["adm_year"] < ay else None,
            residence_type="hosteller" if hosteller else "day_scholar",
            curfew_category="standard" if hosteller else None,
            permanent_address=f"At {rng.choice(names.TOWNS)}, Dist {district}, Odisha",
            permanent_district=district, permanent_state="Odisha",
            permanent_pin=f"75{rng.randint(0, 9999):04d}",
            local_address=(None if hosteller else
                           f"Plot {rng.randint(1, 400)}, {rng.choice(LOCALITIES)}, Bhubaneswar"),
            consent_recorded_at=(datetime(ay, 8, 20, 10, 0, tzinfo=UTC)
                                 if rng.random() < 0.85 else None),
            import_source="seed",
        )  # fmt: skip
        dept_teachers = c.teachers_by_dept.get(branch.department.code) or c.teachers_by_dept["CSE"]
        s.proctor = rng.choice(dept_teachers)
        s.restricted = StudentRestricted(
            category=rng.choices(CATEGORIES, CATEGORY_WEIGHTS)[0],
            disciplinary_notes=("Warned for late return (synthetic)" if rng.random() < 0.03
                                else None),
        )  # fmt: skip

        father = Guardian(full_name=f"{_first_name(rng, 'M')} {last}", relation="father",
                          mobile=_phone(rng), preferred_language=rng.choices(["or", "en"], [75, 25])[0],
                          verified=rng.random() < 0.8)  # fmt: skip
        s.guardian_links.append(StudentGuardian(guardian=father, is_primary=True,
                                                can_approve_gate_pass=True))  # fmt: skip
        if rng.random() < 0.75:
            mother = Guardian(full_name=f"{_first_name(rng, 'F')} {last}", relation="mother",
                              mobile=_phone(rng), preferred_language="or",
                              verified=rng.random() < 0.7)  # fmt: skip
            s.guardian_links.append(StudentGuardian(
                guardian=mother, can_approve_gate_pass=rng.random() < 0.5))  # fmt: skip

        if hosteller:
            bed, hostel = c.free_beds[gender].popleft()
            s.mess = hostel.mess
            session.add(BedAllotment(student=s, bed=bed,
                                     from_date=s.first_admission_date + timedelta(days=5)))  # fmt: skip

        tuition = 62000 if p["programme"] in ("01", "21") else 58000
        charges = [("TUITION", tuition, date(ay, 8, 31))]
        if hosteller:
            charges += [("HOSTEL", 28000, date(ay, 8, 31)), ("MESS", 26000, date(ay, 9, 30))]
        for head, amount, due_date in charges:
            paid = amount if rng.random() < 0.88 else rng.choice([0, amount // 2])
            session.add(StudentDue(student=s, fee_head=c.fee_heads[head], academic_year=year_label,
                                   amount_due=amount, amount_paid=paid, due_date=due_date))  # fmt: skip
        students.append(s)
    session.add_all(students)
    session.flush()


def seed_database(
    session: Session, *, rng_seed: int = 2026, scale: float = 1.0, today: date | None = None
) -> dict[str, int]:
    """Fill an empty schema. Does not commit; the caller decides."""
    rng = random.Random(rng_seed)
    today = today or date.today()
    ay = academic_year_start(today, AcademicCalendar())
    seed_reference(session)
    campus = _build_structure(session, rng)
    _build_staff(session, rng, campus, today)
    _build_students(session, rng, campus, ay, scale, today)
    for name, stops, morning, evening in (
        ("Bhubaneswar - Campus", ["Master Canteen", "Vani Vihar", "Jaydev Vihar", "Campus"], "07:15", "16:45"),
        ("Cuttack - Campus", ["Badambadi", "Link Road", "Khan Nagar", "Campus"], "06:50", "17:00"),
        ("Puri - Campus", ["Puri Bus Stand", "Pipili", "Campus"], "06:30", "17:15"),
    ):  # fmt: skip
        session.add(
            BusRoute(name=name, stops=stops, morning_departure=morning, evening_departure=evening)
        )
    session.flush()
    return {
        name: session.scalar(select(func.count()).select_from(model)) or 0
        for name, model in (("students", Student), ("staff", Staff), ("guardians", Guardian),
                            ("hostels", Hostel), ("rooms", Room), ("beds", Bed),
                            ("bed_allotments", BedAllotment), ("assets", Asset),
                            ("dues", StudentDue), ("sections", Section))
    }  # fmt: skip


def reset_database(session: Session) -> None:
    """Empty every table (keeps the schema)."""
    names_ = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    session.execute(text(f"TRUNCATE {names_} RESTART IDENTITY CASCADE"))
