# ruff: noqa: E501
"""Stores: stock with a movement history, low-stock list, issue to staff."""

import csv
import io
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import audit
from app.engine import requests as eng
from app.models import Asset, Staff, StockItem, StockMovement
from app.security.principal import Principal
from app.services.qol import QolError


def _may(who: Principal) -> None:
    if not who.has_role("stores", "admin", "super_admin", "principal", "vice_principal"):
        raise eng.NotAllowed("not allowed")


def _d(i: StockItem) -> dict:
    return {"id": i.id, "name": i.name, "unit": i.unit, "quantity": i.quantity, "reorder_level": i.reorder_level, "location": i.location, "low": i.quantity <= i.reorder_level}


def items(session: Session, who: Principal, low_only: bool = False) -> list[dict]:
    _may(who)
    out = [_d(i) for i in session.scalars(select(StockItem).order_by(StockItem.name))]
    return [i for i in out if i["low"]] if low_only else out


def add_item(session: Session, who: Principal, name: str, unit: str, quantity: int, reorder_level: int, location: str | None) -> dict:
    _may(who)
    name = (name or "").strip()
    if not name or quantity < 0 or reorder_level < 0:
        raise QolError("give a name and non-negative numbers")
    if session.scalar(select(StockItem).where(StockItem.name == name)):
        raise QolError("this item already exists; receive stock against it instead")
    i = StockItem(name=name[:100], unit=(unit or "pcs")[:12], quantity=0, reorder_level=reorder_level, location=(location or None))
    session.add(i)
    session.flush()
    if quantity:
        _move(session, who, i, quantity, "opening stock", None)
    audit.record(session, actor_kind="staff", actor_key=who.key, action="stock.item_added", object_type="stock_item", object_id=str(i.id), detail={"name": name})
    return _d(i)


def _move(session: Session, who: Principal, item: StockItem, change: int, reason: str, for_staff_id: int | None) -> None:
    if item.quantity + change < 0:
        raise QolError(f"only {item.quantity} {item.unit} of {item.name} in stock")
    item.quantity += change
    session.add(StockMovement(item_id=item.id, change=change, balance=item.quantity, reason=reason[:160], by_staff_id=who.id, for_staff_id=for_staff_id, at=datetime.now(UTC)))


def adjust(session: Session, who: Principal, item_id: int, change: int, reason: str, for_staff_code: str | None = None) -> dict:
    _may(who)
    item = session.get(StockItem, item_id, with_for_update=True)
    if item is None:
        raise QolError("not found")
    if change == 0 or not (reason or "").strip():
        raise QolError("give a non-zero quantity and a reason")
    fid = None
    if for_staff_code:
        s = session.scalar(select(Staff).where(Staff.staff_code == for_staff_code.strip()))
        if s is None:
            raise QolError("no such staff code")
        fid = s.id
    _move(session, who, item, change, reason.strip(), fid)
    audit.record(session, actor_kind="staff", actor_key=who.key, action="stock.moved", object_type="stock_item", object_id=str(item.id), detail={"change": change})
    return _d(item)


def history(session: Session, who: Principal, item_id: int) -> list[dict]:
    _may(who)
    rows = session.scalars(select(StockMovement).where(StockMovement.item_id == item_id).order_by(StockMovement.id.desc()).limit(100))
    return [{"change": m.change, "balance": m.balance, "reason": m.reason, "at": m.at.isoformat(), "by": session.get(Staff, m.by_staff_id).full_name, "for": session.get(Staff, m.for_staff_id).full_name if m.for_staff_id else None} for m in rows]


def csv_export(session: Session, who: Principal) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["item", "unit", "quantity", "reorder_level", "location", "low"])
    for i in items(session, who):
        w.writerow([i["name"], i["unit"], i["quantity"], i["reorder_level"], i["location"] or "", "yes" if i["low"] else ""])
    return buf.getvalue()


def assets(session: Session, who: Principal, status: str | None = None) -> list[dict]:
    _may(who)
    q = select(Asset).order_by(Asset.tag).limit(300)
    if status:
        q = q.where(Asset.status == status)
    return [{"tag": a.tag, "type": a.asset_type, "status": a.status, "purchased": a.purchase_date.isoformat() if a.purchase_date else None} for a in session.scalars(q)]


def set_asset_status(session: Session, who: Principal, tag: str, status: str) -> dict:
    _may(who)
    a = session.scalar(select(Asset).where(Asset.tag == tag))
    if a is None or status not in ("working", "faulty", "under_repair", "retired"):
        raise QolError("not found")
    a.status = status
    audit.record(session, actor_kind="staff", actor_key=who.key, action="asset.status", object_type="asset", object_id=tag, detail={"status": status})
    return {"tag": a.tag, "type": a.asset_type, "status": a.status}
