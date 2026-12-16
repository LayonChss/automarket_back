"""Saves, estado geral, controle de tempo, eventos e catálogo."""
from __future__ import annotations

import random

from fastapi import APIRouter, HTTPException
from pydantic import Field
from sqlalchemy import func, select

from .. import catalog as C
from ..engine.tick import new_game
from ..models import AutomakerContract, Event, ProductionOrder, RawStock, Save, StoreOrder
from ..security import Body, BodyId, PathId
from ..state import game, get_active_id, session, set_active_id, touch_poll, day_progress, day_seconds

router = APIRouter()


def save_out(s: Save) -> dict:
    return {"id": s.id, "company_name": s.company_name, "niche": s.niche, "niche_name": C.NICHES[s.niche]["name"],
            "day": s.day, "cash": round(s.cash, 2), "reputation": s.reputation, "speed": s.speed,
            "paused": s.paused, "bankrupt": s.bankrupt,
            "updated_at": s.updated_at.isoformat() if s.updated_at else None}


class NewSave(Body):
    company_name: str = Field(min_length=1, max_length=80)
    niche: str = Field(max_length=40)


@router.get("/saves")
def list_saves():
    with session() as db:
        active = get_active_id(db)
        saves = db.scalars(select(Save).order_by(Save.updated_at.desc(), Save.id.desc()))
        return {"active_id": active, "saves": [save_out(s) for s in saves]}


@router.post("/saves")
def create_save(body: NewSave):
    if body.niche not in C.NICHES:
        raise HTTPException(400, "Nicho inválido.")
    with session() as db:
        s = new_game(db, body.company_name, body.niche, random.randint(1, 2**30))
        set_active_id(db, s.id)
        return save_out(s)


@router.post("/saves/{save_id}/load")
def load_save(save_id: PathId):
    with session() as db:
        s = db.get(Save, save_id)
        if s is None:
            raise HTTPException(404, "Save não encontrado.")
        s.paused = True
        set_active_id(db, s.id)
        return save_out(s)


@router.delete("/saves/{save_id}")
def delete_save(save_id: PathId):
    with session() as db:
        s = db.get(Save, save_id)
        if s is None:
            raise HTTPException(404, "Save não encontrado.")
        if get_active_id(db) == save_id:
            set_active_id(db, None)
        db.delete(s)
        return {"ok": True}


@router.post("/saves/close")
def close_save():
    with session() as db:
        sid = get_active_id(db)
        if sid and (s := db.get(Save, sid)):
            s.paused = True
        set_active_id(db, None)
        return {"ok": True}


@router.get("/state")
def state():
    touch_poll()
    with game() as (db, s):
        pending = db.scalar(select(func.count()).select_from(StoreOrder).where(
            StoreOrder.save_id == s.id, StoreOrder.status == "pendente")) or 0
        producing = db.scalar(select(func.count()).select_from(ProductionOrder).where(
            ProductionOrder.save_id == s.id, ProductionOrder.status == "em_producao")) or 0
        contracts = db.scalar(select(func.count()).select_from(AutomakerContract).where(
            AutomakerContract.save_id == s.id, AutomakerContract.status == "ativo")) or 0
        arrived = db.scalar(select(func.count()).select_from(RawStock).where(
            RawStock.save_id == s.id, RawStock.new_qty > 0)) or 0
        events = db.scalars(select(Event).where(Event.save_id == s.id).order_by(Event.id.desc()).limit(30))
        return {**save_out(s), "month": (s.day - 1) // 30 + 1, "day_of_month": (s.day - 1) % 30 + 1,
                "next_payroll_in": 30 - s.day % 30 if s.day % 30 else 30,
                "day_progress": day_progress(), "day_seconds": day_seconds(s),
                "loan_balance": round(s.loan_balance, 2), "loan_payment": s.loan_payment,
                "badges": {"pending_orders": pending, "producing": producing, "active_contracts": contracts,
                           "new_materials": arrived},
                "events": [{"id": e.id, "day": e.day, "kind": e.kind, "message": e.message} for e in events]}


class TimeCtl(Body):
    paused: bool | None = None
    speed: int | None = Field(default=None, ge=1, le=8)


@router.post("/time")
def set_time(body: TimeCtl):
    with game() as (db, s):
        if s.bankrupt:
            raise HTTPException(400, "Empresa falida: o tempo não avança mais.")
        if body.paused is not None:
            s.paused = body.paused
        if body.speed is not None:
            s.speed = body.speed
        return save_out(s)


@router.get("/catalog")
def get_catalog():
    """Catálogo estático (nichos, materiais, empresas, máquinas)."""
    return {
        "categories": [{"key": k, "label": C.CATEGORY_LABEL[k], "min_tier": C.CATEGORY_MIN_TIER[k]} for k in C.CATEGORIES],
        "niches": [{"key": k, "name": v["name"], "icon": v["icon"], "description": v["description"],
                    "parts": [{"key": p, "name": C.PARTS[p].name, "is_assembly": C.PARTS[p].is_assembly,
                               "components": C.PARTS[p].components} for p in v["parts"]]}
                   for k, v in C.NICHES.items()],
        "materials": [{"key": k, **v} for k, v in C.MATERIALS.items()],
        "suppliers": [{"key": k, "name": v["name"], "slogan": v["slogan"], "color": v["color"],
                       "materials": list(v["materials"])} for k, v in C.SUPPLIERS.items()],
        "automakers": [{"key": k, **v} for k, v in C.AUTOMAKERS.items()],
        "carriers": [{"key": k, **v} for k, v in C.CARRIERS.items()],
        "machine_types": [{"key": k, **v} for k, v in C.MACHINE_TYPES.items()],
        "machine_tiers": [{"tier": k, **v} for k, v in C.MACHINE_TIERS.items()],
    }


def model_out(m: C.ProductModel) -> dict:
    return {"key": m.key, "part": m.part, "part_name": C.PARTS[m.part].name, "category": m.category,
            "category_label": C.CATEGORY_LABEL[m.category], "name": m.name, "description": m.description,
            "base_quality": m.base_quality, "base_durability": m.base_durability,
            "base_performance": m.base_performance, "base_value": m.base_value, "work": m.work,
            "machine": m.machine, "machine_name": C.MACHINE_TYPES[m.machine]["name"],
            "min_tier": C.CATEGORY_MIN_TIER[m.category], "materials": m.materials,
            "components": m.components, "is_assembly": m.is_assembly}


@router.get("/models")
def niche_models():
    from ..engine import research
    with game() as (db, s):
        done = research.unlocked(db, s)
        return [{**model_out(m), "locked": research.model_lock(done, m)} for m in C.niche_models(s.niche)]
