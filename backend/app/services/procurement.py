# ruff: noqa: E501
"""Vendors, tenders and department budgets.

Accounts, principals and admins set a department's yearly budget. Stores, accounts and leadership keep
the vendor list, put a purchase out for quotes (a tender), and award it. Rules: a tender over Rs 25,000
needs at least two quotes from different vendors; the award cannot take a department past its budget;
nobody awards a tender they cannot see; every award becomes an expense that counts against the budget.
Department heads can read their own department's position."""

import uuid
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import (
    Department,
    DepartmentBudget,
    Expense,
    PurchaseOrder,
    Staff,
    Tender,
    TenderQuote,
    Vendor,
)
from app.security.principal import Principal
from app.services.qol import QolError

BUY = ("stores", "accounts", "principal", "vice_principal", "admin", "super_admin")
BUDGET = ("accounts", "principal", "vice_principal", "admin", "super_admin")
TWO_QUOTES_ABOVE = 25000


def year_of(d: date | None = None) -> str:
    d = d or date.today()
    y = d.year if d.month >= 6 else d.year - 1
    return f"{y}-{(y + 1) % 100:02d}"


def _staff(who: Principal, *roles: str) -> None:
    if who.kind != "staff" or not who.has_role(*roles):
        raise eng.NotAllowed("not allowed")


def _dept(session: Session, code: str) -> Department:
    d = session.scalar(select(Department).where(Department.code == code.strip()))
    if d is None:
        raise QolError("not found")
    return d


def _may_read_dept(session: Session, who: Principal, dept: Department) -> None:
    if who.kind != "staff":
        raise eng.NotAllowed("not allowed")
    if who.has_role(*BUY):
        return
    if any(s.role == "hod" and s.department_id == dept.id for s in who.scopes):
        return
    raise eng.NotAllowed("not allowed")


def spent(session: Session, dept_id: int, year: str) -> int:
    return session.scalar(select(func.coalesce(func.sum(Expense.amount), 0)).where(Expense.department_id == dept_id, Expense.academic_year == year)) or 0


def position(session: Session, who: Principal, dept_code: str, year: str | None = None) -> dict:
    d = _dept(session, dept_code)
    _may_read_dept(session, who, d)
    year = year or year_of()
    b = session.scalar(select(DepartmentBudget.amount).where(DepartmentBudget.department_id == d.id, DepartmentBudget.academic_year == year)) or 0
    used = spent(session, d.id, year)
    return {"department": d.name, "code": d.code, "year": year, "budget": b, "spent": used, "left": b - used}


def set_budget(session: Session, who: Principal, dept_code: str, year: str, amount: int) -> dict:
    _staff(who, *BUDGET)
    d = _dept(session, dept_code)
    if not 0 <= amount <= 100_000_000 or len(year) != 7:
        raise QolError("give a year like 2026-27 and an amount up to Rs 10 crore")
    if amount < spent(session, d.id, year):
        raise QolError("the budget cannot be below what is already spent")
    row = session.scalar(select(DepartmentBudget).where(DepartmentBudget.department_id == d.id, DepartmentBudget.academic_year == year))
    if row is None:
        session.add(DepartmentBudget(department_id=d.id, academic_year=year, amount=amount))
    else:
        row.amount = amount
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="budget.set", object_type="department", object_id=d.code, detail={"year": year, "amount": amount})
    return position(session, who, d.code, year)


def departments(session: Session, who: Principal) -> list[dict]:
    _staff(who, *BUY)
    return [position(session, who, d.code) for d in session.scalars(select(Department).order_by(Department.name))]


def add_vendor(session: Session, who: Principal, name: str, contact: str, gstin: str | None) -> dict:
    _staff(who, *BUY)
    name, contact = name.strip(), contact.strip()
    if not name or not contact:
        raise QolError("give a name and a contact")
    gstin = (gstin or "").strip().upper() or None
    if gstin and len(gstin) != 15:
        raise QolError("a GSTIN has 15 characters")
    if session.scalar(select(Vendor.id).where(func.lower(Vendor.name) == name.lower())):
        raise QolError("this vendor is already listed")
    v = Vendor(name=name, contact=contact, gstin=gstin)
    session.add(v)
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="vendor.added", object_type="vendor", object_id=str(v.id), detail={})
    return _v(v)


def _v(v: Vendor) -> dict:
    return {"id": v.id, "name": v.name, "contact": v.contact, "gstin": v.gstin, "active": v.active}


def vendors(session: Session, who: Principal) -> list[dict]:
    _staff(who, *BUY)
    return [_v(v) for v in session.scalars(select(Vendor).where(Vendor.active.is_(True)).order_by(Vendor.name))]


def retire_vendor(session: Session, who: Principal, vid: int) -> dict:
    _staff(who, *BUY)
    v = session.get(Vendor, vid)
    if v is None:
        raise QolError("not found")
    v.active = False
    audit.record(session, actor_kind="staff", actor_key=who.key, action="vendor.retired", object_type="vendor", object_id=str(v.id), detail={})
    return _v(v)


def open_tender(session: Session, who: Principal, title: str, dept_code: str, estimate: int, closes_on: date) -> dict:
    _staff(who, *BUY)
    d = _dept(session, dept_code)
    if len(title.strip()) < 5 or not 1 <= estimate <= 100_000_000:
        raise QolError("give a title and an estimate in rupees")
    if closes_on < date.today():
        raise QolError("the closing date is in the past")
    t = Tender(title=title.strip()[:160], department_id=d.id, estimate=estimate, closes_on=closes_on, created_by_staff_id=who.id)
    session.add(t)
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="tender.opened", object_type="tender", object_id=str(t.id), detail={"estimate": estimate})
    return _t(session, t)


def _t(session: Session, t: Tender) -> dict:
    d = session.get(Department, t.department_id)
    qs = session.execute(select(TenderQuote, Vendor).join(Vendor, Vendor.id == TenderQuote.vendor_id).where(TenderQuote.tender_id == t.id).order_by(TenderQuote.amount))
    return {
        "id": t.id, "title": t.title, "department": d.name, "code": d.code, "estimate": t.estimate, "closes_on": t.closes_on.isoformat(), "status": t.status,
        "award_note": t.award_note, "awarded_quote_id": t.awarded_quote_id,
        "quotes": [{"id": q.id, "vendor": v.name, "amount": q.amount, "note": q.note} for q, v in qs],
    }  # fmt: skip


def tenders(session: Session, who: Principal) -> list[dict]:
    _staff(who, *BUY)
    return [_t(session, t) for t in session.scalars(select(Tender).order_by(Tender.id.desc()).limit(100))]


def quote(session: Session, who: Principal, tid: int, vendor_id: int, amount: int, note: str | None) -> dict:
    _staff(who, *BUY)
    t = session.get(Tender, tid)
    if t is None:
        raise QolError("not found")
    if t.status != "open":
        raise QolError("this tender is not open")
    v = session.get(Vendor, vendor_id)
    if v is None or not v.active:
        raise QolError("choose a listed vendor")
    if amount <= 0:
        raise QolError("give the quoted amount")
    if session.scalar(select(TenderQuote.id).where(TenderQuote.tender_id == t.id, TenderQuote.vendor_id == v.id)):
        raise QolError("this vendor has already quoted")
    session.add(TenderQuote(tender_id=t.id, vendor_id=v.id, amount=amount, note=(note or "")[:200] or None))
    session.flush()
    return _t(session, t)


def award(session: Session, who: Principal, tid: int, quote_id: int, note: str) -> dict:
    _staff(who, *BUDGET)  # buying staff gather quotes; accounts and leadership award
    t = session.get(Tender, tid)
    if t is None:
        raise QolError("not found")
    if t.status != "open":
        raise QolError("this tender is not open")
    qs = list(session.scalars(select(TenderQuote).where(TenderQuote.tender_id == t.id)))
    q = next((x for x in qs if x.id == quote_id), None)
    if q is None:
        raise QolError("choose one of this tender's quotes")
    if t.estimate > TWO_QUOTES_ABOVE and len(qs) < 2:
        raise QolError("a tender over Rs 25,000 needs at least two quotes")
    cheapest = min(x.amount for x in qs)
    if q.amount > cheapest and len((note or "").strip()) < 10:
        raise QolError("you chose a dearer quote; write why, in at least 10 characters")
    year = year_of()
    b = session.scalar(select(DepartmentBudget.amount).where(DepartmentBudget.department_id == t.department_id, DepartmentBudget.academic_year == year)) or 0
    if spent(session, t.department_id, year) + q.amount > b:
        raise QolError("this would take the department past its budget")
    t.status, t.awarded_quote_id, t.award_note = "awarded", q.id, (note or "").strip()[:300] or None
    session.add(Expense(department_id=t.department_id, academic_year=year, amount=q.amount, description=f"Tender: {t.title}"[:200], vendor_id=q.vendor_id, tender_id=t.id, recorded_by_staff_id=who.id))
    po = PurchaseOrder(po_no=f"PO-{uuid.uuid4().hex[:8].upper()}", tender_id=t.id, vendor_id=q.vendor_id, amount=q.amount)
    session.add(po)
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="tender.awarded", object_type="tender", object_id=str(t.id), detail={"quote": q.id, "amount": q.amount})
    return _t(session, t)


def cancel_tender(session: Session, who: Principal, tid: int) -> dict:
    _staff(who, *BUY)
    t = session.get(Tender, tid)
    if t is None:
        raise QolError("not found")
    if t.status != "open":
        raise QolError("only an open tender can be cancelled")
    t.status = "cancelled"
    audit.record(session, actor_kind="staff", actor_key=who.key, action="tender.cancelled", object_type="tender", object_id=str(t.id), detail={})
    return _t(session, t)


def spend(session: Session, who: Principal, dept_code: str, amount: int, description: str, vendor_id: int | None) -> dict:
    """A direct purchase (no tender), still counted against the budget."""
    _staff(who, *BUY)
    d = _dept(session, dept_code)
    if amount <= 0 or len(description.strip()) < 5:
        raise QolError("give an amount and a description")
    if amount > TWO_QUOTES_ABOVE:
        raise QolError("a purchase over Rs 25,000 must go through a tender")
    year = year_of()
    pos = position(session, who, d.code, year)
    if amount > pos["left"]:
        raise QolError("this would take the department past its budget")
    session.add(Expense(department_id=d.id, academic_year=year, amount=amount, description=description.strip()[:200], vendor_id=vendor_id, recorded_by_staff_id=who.id))
    session.flush()
    audit.record(session, actor_kind="staff", actor_key=who.key, action="expense.recorded", object_type="department", object_id=d.code, detail={"amount": amount})
    return position(session, who, d.code, year)


def staff_name(session: Session, sid: int) -> str | None:
    s = session.get(Staff, sid)
    return s.full_name if s else None


# ---------------------------------------------------------------- purchase orders: receive, then pay


def _po(session: Session, po: PurchaseOrder) -> dict:
    t, v = session.get(Tender, po.tender_id), session.get(Vendor, po.vendor_id)
    d = session.get(Department, t.department_id)
    return {
        "id": po.id, "po_no": po.po_no, "title": t.title, "department": d.name, "vendor": v.name, "amount": po.amount, "status": po.status,
        "received_on": po.received_on.isoformat() if po.received_on else None, "received_note": po.received_note,
        "invoice_no": po.invoice_no, "paid_on": po.paid_on.isoformat() if po.paid_on else None, "paid_ref": po.paid_ref,
    }  # fmt: skip


def orders(session: Session, who: Principal) -> list[dict]:
    _staff(who, *BUY)
    return [_po(session, p) for p in session.scalars(select(PurchaseOrder).order_by(PurchaseOrder.id.desc()).limit(100))]


def receive(session: Session, who: Principal, po_id: int, note: str) -> dict:
    """Stores confirm the goods or work arrived. The person who paid cannot also be the one who received."""
    _staff(who, *BUY)
    po = session.get(PurchaseOrder, po_id)
    if po is None:
        raise QolError("not found")
    if po.status != "ordered":
        raise QolError("only an ordered purchase can be received")
    if len((note or "").strip()) < 5:
        raise QolError("say what arrived and in what condition")
    po.status, po.received_on, po.received_by_staff_id, po.received_note = "received", date.today(), who.id, note.strip()[:300]
    audit.record(session, actor_kind="staff", actor_key=who.key, action="po.received", object_type="purchase_order", object_id=po.po_no, detail={})
    return _po(session, po)


def pay(session: Session, who: Principal, po_id: int, invoice_no: str, invoice_amount: int, reference: str) -> dict:
    """Accounts pay only what was received, only against an invoice that matches the order, and never
    the person who received it (two people, two steps)."""
    _staff(who, *BUDGET)
    po = session.get(PurchaseOrder, po_id)
    if po is None:
        raise QolError("not found")
    if po.status != "received":
        raise QolError("pay only after the goods are received")
    if po.received_by_staff_id == who.id:
        raise eng.NotAllowed("the person who received the goods cannot also pay for them")
    if invoice_amount != po.amount:
        raise QolError(f"the invoice (Rs {invoice_amount}) does not match the order (Rs {po.amount})")
    if not invoice_no.strip() or len(reference.strip()) < 4:
        raise QolError("give the invoice number and the payment reference")
    po.status, po.invoice_no, po.paid_on, po.paid_by_staff_id, po.paid_ref = "paid", invoice_no.strip()[:40], date.today(), who.id, reference.strip()[:60]
    audit.record(session, actor_kind="staff", actor_key=who.key, action="po.paid", object_type="purchase_order", object_id=po.po_no, detail={"amount": po.amount})
    return _po(session, po)


def cancel_order(session: Session, who: Principal, po_id: int) -> dict:
    """Before anything arrives, an order can be cancelled; the money goes back to the budget."""
    _staff(who, *BUDGET)
    po = session.get(PurchaseOrder, po_id)
    if po is None:
        raise QolError("not found")
    if po.status != "ordered":
        raise QolError("only an order that has not arrived can be cancelled")
    po.status = "cancelled"
    for e in session.scalars(select(Expense).where(Expense.tender_id == po.tender_id)):
        session.delete(e)
    t = session.get(Tender, po.tender_id)
    t.status, t.award_note = "cancelled", "Order cancelled"
    audit.record(session, actor_kind="staff", actor_key=who.key, action="po.cancelled", object_type="purchase_order", object_id=po.po_no, detail={})
    return _po(session, po)
