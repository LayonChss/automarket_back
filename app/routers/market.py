"""Mercado de matérias-primas e loja online do jogador."""
from __future__ import annotations

from fastapi import APIRouter, Query
from pydantic import Field
from sqlalchemy import select

from .. import catalog as C
from ..engine import formulas as F
from ..engine import market, store
from ..engine.common import rng_for
from ..models import MaterialIndex, PriceHistory, StoreListing, StoreOrder, SupplierPrice
from ..security import Body, BodyId, PathId
from ..state import game

router = APIRouter()


@router.get("/market/materials")
def materials(history_days: int = Query(30, ge=0, le=3650)):
    with game() as (db, s):
        prices = list(db.scalars(select(SupplierPrice).where(SupplierPrice.save_id == s.id)))
        idx = {r.material: r for r in db.scalars(select(MaterialIndex).where(MaterialIndex.save_id == s.id))}
        hist = list(db.scalars(select(PriceHistory).where(
            PriceHistory.save_id == s.id, PriceHistory.day >= s.day - history_days).order_by(PriceHistory.day)))
        prev = {(h.supplier, h.material): h.price for h in hist if h.day == s.day - 1}
        week = {(h.supplier, h.material): h.price for h in hist if h.day == s.day - 7}
        series: dict[str, dict[int, dict]] = {}
        for h in hist:
            series.setdefault(h.material, {}).setdefault(h.day, {"day": h.day})[h.supplier] = h.price
        offers = []
        for sp in prices:
            p1 = prev.get((sp.supplier, sp.material), sp.price)
            p7 = week.get((sp.supplier, sp.material))
            offers.append({"supplier": sp.supplier, "material": sp.material, "price": sp.price,
                           "change_1d": round((sp.price / p1 - 1) * 100, 2) if p1 else 0,
                           "change_7d": round((sp.price / p7 - 1) * 100, 2) if p7 else None,
                           "leader": C.material_leader(sp.material) == sp.supplier,
                           "lead_days": C.lead_days(sp.supplier, sp.material)})
        deliveries = [{"id": d.id, "supplier": d.supplier, "supplier_name": C.SUPPLIERS[d.supplier]["name"],
                       "material": d.material, "material_name": C.MATERIALS[d.material]["name"],
                       "unit": C.MATERIALS[d.material]["unit"], "qty": d.qty, "total": round(d.qty * d.unit_price, 2),
                       "arrival_day": d.arrival_day, "days_left": d.arrival_day - s.day,
                       "lead_days": max(1, d.arrival_day - d.day_ordered)}
                      for d in market.pending_deliveries(db, s)]
        return {
            "offers": offers, "deliveries": deliveries, "next_revision_day": market.next_revision_day(s.day),
            "news": [{"material": m, "material_name": C.MATERIALS[m]["name"], "reason": r.shock_reason,
                      "shock": r.shock, "days_left": _shock_days_left(s.day, r.shock_days)} for m, r in idx.items() if r.shock_reason],
            "history": {m: sorted(d.values(), key=lambda x: x["day"]) for m, d in series.items()},
        }


class Buy(Body):
    supplier: str = Field(max_length=40)
    material: str = Field(max_length=40)
    qty: float = Field(gt=0, le=100000)


@router.post("/market/buy")
def buy(body: Buy):
    with game() as (db, s):
        return market.buy_material(db, s, body.supplier, body.material, body.qty)


# ---------------------------------------------------------------- loja
@router.get("/store")
def store_view():
    with game() as (db, s):
        values = market.model_values(db, s)
        stock = store.stock_by_model(db, s)
        listings = {l.model: l for l in db.scalars(select(StoreListing).where(StoreListing.save_id == s.id))}
        unit_costs = store.unit_costs(db, s)
        products = []
        for m in C.niche_models(s.niche):
            ref = store.reference_value(db, s, m.key, values)
            qty, sc, attrs = store.stock_score(db, s, m.key)
            lst = listings.get(m.key)
            item = {"model": m.key, "name": m.name, "part": m.part, "part_name": C.PARTS[m.part].name,
                    "category": m.category, "category_label": C.CATEGORY_LABEL[m.category],
                    "market_value": ref, "stock": qty, "unit_cost": round(unit_costs.get(m.key, 0), 2) or None,
                    "attrs": {"quality": round(attrs[0], 1), "durability": round(attrs[1], 1),
                              "performance": round(attrs[2], 1)} if attrs else None,
                    "listing": None}
            if lst:
                lam = F.demand_lambda(m.base_demand, s.reputation, lst.price, ref)
                item["listing"] = {"price": lst.price, "active": lst.active,
                                   "demand": F.demand_label(lst.price, ref) if lst.active else None,
                                   "expected_units_day": round(lam, 2) if lst.active else 0,
                                   "ratio": round(lst.price / ref * 100, 1) if ref else None}
            products.append(item)
        orders = list(db.scalars(select(StoreOrder).where(StoreOrder.save_id == s.id).order_by(StoreOrder.id.desc()).limit(150)))
        return {"products": products, "orders": [order_out(o, stock, s.day, unit_costs) for o in orders],
                "tax_rate": C.SALES_TAX, "next_revision_day": market.next_revision_day(s.day),
                "carriers": [{"key": k, **v} for k, v in C.CARRIERS.items()]}


def order_out(o: StoreOrder, stock: dict[str, int], day: int, unit_costs: dict[str, float]) -> dict:
    m = C.PRODUCT_MODELS[o.model]
    value = o.qty * o.unit_price
    cost = o.cost if o.status in ("enviado", "entregue") else round(unit_costs.get(o.model, 0) * o.qty, 2)
    return {"id": o.id, "model": o.model, "name": m.name, "category_label": C.CATEGORY_LABEL[m.category],
            "customer": o.customer, "qty": o.qty, "unit_price": o.unit_price, "total": round(value, 2),
            "day_ordered": o.day_ordered, "ship_by": o.ship_by, "deliver_by": o.deliver_by,
            "days_to_ship": o.ship_by - day, "status": o.status, "carrier": o.carrier, "freight": o.freight,
            "arrival_day": o.arrival_day, "late": o.late, "in_stock": stock.get(o.model, 0) >= o.qty,
            "freight_quotes": {k: F.freight_cost(c, value) for k, c in C.CARRIERS.items()},
            "cost": cost, "cost_estimated": o.status not in ("enviado", "entregue"),
            "tax": round(value * C.SALES_TAX, 2),
            "profit": round(value - cost - o.freight - value * C.SALES_TAX, 2) if o.status in ("enviado", "entregue") else None,
            "paid": o.status == "entregue"}


class Listing(Body):
    price: float = Field(gt=0, le=100_000_000)
    active: bool = True


@router.put("/store/listings/{model}")
def put_listing(model: str, body: Listing):
    with game() as (db, s):
        store.upsert_listing(db, s, model, body.price, body.active)
        return {"message": "Anúncio atualizado."}


class Ship(Body):
    carrier: str = Field(max_length=40)


@router.post("/store/orders/{order_id}/ship")
def ship(order_id: PathId, body: Ship):
    with game() as (db, s):
        return store.ship_order(db, s, order_id, body.carrier, rng_for(s, salt=order_id))


def _shock_days_left(day: int, revisions: int) -> int:
    """O choque dura alguns reajustes; converte isso em dias até ele acabar."""
    d = day
    revisions = min(revisions, 3)
    for _ in range(revisions):
        d = market.next_revision_day(d)
    return d - day
