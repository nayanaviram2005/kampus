# ruff: noqa: E501
"""Demo content for the working sections. Run by the seed command, not by the test fixtures."""

from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.calendar import IST
from app.models import AlumniRecord, FeedbackRound, HealthSlot, StockItem, Teaching, Venue


def seed_ops_demo(session: Session) -> None:
    for name, kind, cap in (("Main Auditorium", "hall", 400), ("Seminar Hall A", "hall", 80), ("Computer Lab 2", "lab", 60), ("Cricket Ground", "ground", 200), ("College Bus (45 seats)", "vehicle", 45)):
        if not session.scalar(select(Venue).where(Venue.name == name)):
            session.add(Venue(name=name, kind=kind, capacity=cap))
    for name, unit, qty, low, loc in (("A4 paper", "ream", 40, 15, "Store 1"), ("Whiteboard markers", "box", 6, 8, "Store 1"), ("Chalk", "box", 25, 10, "Store 1"), ("Lab coats", "pcs", 12, 10, "Store 2"), ("Printer toner", "pcs", 3, 2, "Store 2")):
        if not session.scalar(select(StockItem).where(StockItem.name == name)):
            session.add(StockItem(name=name, unit=unit, quantity=qty, reorder_level=low, location=loc))
    for nm, yr, br, co, role, city, mentor, topics in (
        ("Asha Rout", 2018, "CSE", "Infosys", "Senior Engineer", "Pune", True, ["campus placements", "web development"]),
        ("Biswajit Nayak", 2016, "ME", "Tata Motors", "Design Engineer", "Jamshedpur", True, ["core jobs", "GATE"]),
        ("Pallavi Sahoo", 2019, "EE", "L&T", "Project Engineer", "Bhubaneswar", True, ["higher studies", "interviews"]),
        ("Rakesh Das", 2014, "CE", "Self-employed", "Contractor", "Cuttack", False, []),
    ):
        if not session.scalar(select(AlumniRecord).where(AlumniRecord.full_name == nm)):
            session.add(AlumniRecord(full_name=nm, grad_year=yr, branch_code=br, company=co, role=role, city=city, email=f"{nm.split()[0].lower()}@example.com", mentor=mentor, topics=topics))
    today = date.today()
    for kind, h0, h1, mins in (("health", 10, 13, 15), ("counselling", 14, 16, 45)):
        for d in range(1, 6):
            t = datetime.combine(today + timedelta(days=d), time(h0), tzinfo=IST)
            end = datetime.combine(today + timedelta(days=d), time(h1), tzinfo=IST)
            while t + timedelta(minutes=mins) <= end:
                if not session.scalar(select(HealthSlot.id).where(HealthSlot.kind == kind, HealthSlot.starts_at == t)):
                    session.add(HealthSlot(kind=kind, starts_at=t, minutes=mins))
                t += timedelta(minutes=mins)
    first = session.execute(select(Teaching.section_id, Teaching.term).order_by(Teaching.id).limit(1)).first()
    if first and not session.scalar(select(FeedbackRound.id).limit(1)):
        session.add(FeedbackRound(term=first[1], section_id=first[0], closes_on=today + timedelta(days=14)))
    session.flush()
