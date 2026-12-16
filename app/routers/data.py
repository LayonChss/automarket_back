"""Inventário e finanças."""
from __future__ import annotations

from fastapi import APIRouter, Query
from sqlalchemy import select

from .. import catalog as C
from ..engine import expenses, finance, market, tutorial
from ..engine import formulas as F
from ..models import PartLot, RawStock, SupplierPrice
from ..state import game

router = APIRouter()


@router.get("/inventory/raw")
def raw():
    with game() as (db, s):
        rows = {r.material: r for r in db.scalars(select(RawStock).where(RawStock.save_id == s.id))}
        best = {}
        for sp in db.scalars(select(SupplierPrice).where(SupplierPrice.save_id == s.id)):
            best[sp.material] = min(best.get(sp.material, 1e18), sp.price)
        used_by = {}
        for m in C.niche_models(s.niche):
            for mat in m.materials:
                used_by.setdefault(mat, set()).add(C.PARTS[m.part].name)
        coming: dict[str, float] = {}
        for d in market.pending_deliveries(db, s):
            coming[d.material] = coming.get(d.material, 0) + d.qty
        items = []
        for k, info in C.MATERIALS.items():
            r = rows.get(k)
            qty = r.qty if r else 0
            items.append({"material": k, "name": info["name"], "unit": info["unit"], "qty": round(qty, 3),
                          "avg_cost": round(r.avg_cost, 2) if r and qty > 1e-6 else 0, "market_price": best.get(k),
                          "value": round(qty * (r.avg_cost if r else 0), 2) if qty > 1e-6 else 0,
                          "used_by": sorted(used_by.get(k, [])), "coming": round(coming.get(k, 0), 3),
                          "arrived": round(r.new_qty or 0, 3) if r else 0})
        return {"items": items, "total_value": round(sum(i["value"] for i in items), 2)}


@router.post("/inventory/raw/seen")
def raw_seen():
    """O jogador abriu o estoque: as chegadas deixam de ser novidade."""
    with game() as (db, s):
        for r in db.scalars(select(RawStock).where(RawStock.save_id == s.id, RawStock.new_qty > 0)):
            r.new_qty = 0
        return {"ok": True}


@router.get("/inventory/parts")
def parts():
    with game() as (db, s):
        values = market.model_values(db, s)
        lots = list(db.scalars(select(PartLot).where(PartLot.save_id == s.id, PartLot.qty > 0)
                               .order_by(PartLot.model, PartLot.id)))
        items = []
        for l in lots:
            m = C.PRODUCT_MODELS[l.model]
            mv = F.market_value(values.get(l.model, m.base_value), l.quality, l.durability, l.performance)
            items.append({"id": l.id, "model": l.model, "name": m.name, "part": m.part,
                          "part_name": C.PARTS[m.part].name, "category": m.category,
                          "category_label": C.CATEGORY_LABEL[m.category], "is_assembly": m.is_assembly,
                          "qty": l.qty, "quality": l.quality, "durability": l.durability,
                          "performance": l.performance, "unit_cost": round(l.unit_cost, 2),
                          "market_value": mv, "day_created": l.day_created})
        return {"items": items, "total_cost": round(sum(i["qty"] * i["unit_cost"] for i in items), 2),
                "total_market": round(sum(i["qty"] * i["market_value"] for i in items), 2)}


@router.get("/finance/report")
def finance_report(period: int = Query(30, ge=0, le=100_000)):
    with game() as (db, s):
        return finance.report(db, s, period if period > 0 else None)


@router.get("/finance/expenses")
def finance_expenses():
    with game() as (db, s):
        return expenses.overview(db, s)


@router.post("/finance/loan/payoff")
def loan_payoff():
    with game() as (db, s):
        return expenses.payoff_loan(db, s)


@router.get("/tutorial")
def tutorial_status():
    with game() as (db, s):
        return tutorial.status(db, s)
