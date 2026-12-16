"""Contratos: fornecedores, montadoras, penalidades e histórico."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import select

from .. import catalog as C
from ..engine import contracts as K
from ..models import AutomakerContract, AutomakerOffer, Penalty, SupplierContract
from ..security import Body, BodyId, PathId
from ..state import game

router = APIRouter(prefix="/contracts")


def sup_out(c: SupplierContract) -> dict:
    return {"id": c.id, "kind": "fornecedor", "supplier": c.supplier, "counterparty": C.SUPPLIERS[c.supplier]["name"],
            "material": c.material, "material_name": C.MATERIALS[c.material]["name"],
            "unit": C.MATERIALS[c.material]["unit"], "monthly_volume": c.monthly_volume, "unit_price": c.unit_price,
            "monthly_cost": round(c.unit_price * c.monthly_volume, 2), "months": c.months,
            "deliveries_done": c.deliveries_done, "day_signed": c.day_signed, "next_delivery": c.next_delivery,
            "status": c.status, "day_closed": c.day_closed,
            "remaining_value": round((c.months - c.deliveries_done) * c.unit_price * c.monthly_volume, 2),
            "total_value": round(c.months * c.unit_price * c.monthly_volume, 2)}


def am_base(o) -> dict:
    return {"id": o.id, "automaker": o.automaker, "counterparty": C.AUTOMAKERS[o.automaker]["name"],
            "part": o.part, "part_name": C.PARTS[o.part].name, "category": o.category,
            "category_label": C.CATEGORY_LABEL[o.category], "qty_per_period": o.qty_per_period,
            "periods": o.periods, "period_days": o.period_days, "min_quality": o.min_quality,
            "min_durability": o.min_durability, "min_performance": o.min_performance, "unit_price": o.unit_price,
            "total_value": round(o.unit_price * o.qty_per_period * o.periods, 2)}


def am_out(db, s, c: AutomakerContract) -> dict:
    eligible = sum(l.qty for l in K.eligible_lots(db, s, c)) if c.status == "ativo" else 0
    return {**am_base(c), "kind": "montadora", "day_signed": c.day_signed, "current_period": c.current_period,
            "period_end": c.period_end, "days_left": c.period_end - s.day, "delivered_period": c.delivered_period,
            "delivered_total": c.delivered_total, "status": c.status, "day_closed": c.day_closed,
            "eligible_stock": eligible}


def lock_info(s) -> dict:
    return {"min_reputation": C.CONTRACTS_MIN_REPUTATION, "reputation": s.reputation,
            "locked": s.reputation < C.CONTRACTS_MIN_REPUTATION}


@router.get("/suppliers")
def suppliers():
    with game() as (db, s):
        active = list(db.scalars(select(SupplierContract).where(
            SupplierContract.save_id == s.id, SupplierContract.status == "ativo").order_by(SupplierContract.id)))
        return {"offers": K.supplier_offers(db, s), "active": [sup_out(c) for c in active], **lock_info(s)}


class SignSupplier(Body):
    supplier: str = Field(max_length=40)
    material: str = Field(max_length=40)
    volume_tier: int = Field(ge=0, le=2)
    months: int = Field(ge=1, le=120)


@router.post("/suppliers")
def sign_supplier(body: SignSupplier):
    with game() as (db, s):
        c = K.sign_supplier(db, s, body.supplier, body.material, body.volume_tier, body.months)
        return {"message": f"Contrato #{c.id} assinado. Primeira entrega recebida."}


@router.post("/suppliers/{contract_id}/cancel")
def cancel_supplier(contract_id: PathId):
    with game() as (db, s):
        return K.cancel_supplier(db, s, contract_id)


@router.get("/automakers")
def automakers():
    with game() as (db, s):
        offers = list(db.scalars(select(AutomakerOffer).where(AutomakerOffer.save_id == s.id).order_by(AutomakerOffer.id)))
        active = list(db.scalars(select(AutomakerContract).where(
            AutomakerContract.save_id == s.id, AutomakerContract.status == "ativo").order_by(AutomakerContract.id)))
        return {"offers": [{**am_base(o), "expires_in": o.expires_day - s.day} for o in offers],
                "active": [am_out(db, s, c) for c in active], **lock_info(s)}


@router.post("/automakers/offers/{offer_id}/sign")
def sign_automaker(offer_id: PathId):
    with game() as (db, s):
        c = K.sign_automaker(db, s, offer_id)
        return {"message": f"Contrato #{c.id} assinado com {C.AUTOMAKERS[c.automaker]['name']}."}


class Deliver(Body):
    qty: int = Field(ge=1, le=1_000_000)


@router.post("/automakers/{contract_id}/deliver")
def deliver(contract_id: PathId, body: Deliver):
    with game() as (db, s):
        return K.deliver_automaker(db, s, contract_id, body.qty)


@router.post("/automakers/{contract_id}/cancel")
def cancel_automaker(contract_id: PathId):
    with game() as (db, s):
        return K.cancel_automaker(db, s, contract_id)


@router.get("/penalties")
def penalties():
    with game() as (db, s):
        rows = list(db.scalars(select(Penalty).where(Penalty.save_id == s.id).order_by(Penalty.id.desc())))
        return {"total": round(sum(p.amount for p in rows), 2),
                "reputation_lost": round(sum(p.reputation_loss for p in rows), 1),
                "items": [{"id": p.id, "kind": p.contract_kind, "contract_id": p.contract_id,
                           "counterparty": p.counterparty, "reason": p.reason, "amount": p.amount,
                           "reputation_loss": p.reputation_loss, "day": p.day} for p in rows]}


@router.get("/history")
def history():
    with game() as (db, s):
        sups = [sup_out(c) for c in db.scalars(select(SupplierContract).where(SupplierContract.save_id == s.id))]
        ams = [am_out(db, s, c) for c in db.scalars(select(AutomakerContract).where(AutomakerContract.save_id == s.id))]
        items = sorted(sups + ams, key=lambda x: (x["day_signed"], x["id"]), reverse=True)
        return {"items": items}
