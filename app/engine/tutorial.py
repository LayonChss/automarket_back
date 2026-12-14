"""Objetivos do tutorial interativo, verificados a partir do estado real do jogo."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import catalog as C
from ..models import (Employee, MaterialDelivery, Machine, PartLot, ProductionOrder, Save, StoreListing,
                      StoreOrder)
from . import research
from .common import raw_row

TUTORIAL_QTY = 10


def status(db: Session, save: Save) -> dict:
    part_key = C.NICHES[save.niche]["tutorial_part"]
    part = C.PARTS[part_key]
    model = C.PRODUCT_MODELS[f"{part_key}:basico:0"]
    tier1 = C.MACHINE_TIERS[1]
    prefix = f"{part_key}:"

    def count(stmt) -> int:
        return db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    employees = count(select(Employee.id).where(Employee.save_id == save.id))
    machines = list(db.scalars(select(Machine).where(Machine.save_id == save.id, Machine.mtype == part.machine)))
    staffed = any(count(select(Employee.id).where(Employee.machine_id == m.id)) > 0 for m in machines)
    orders = count(select(ProductionOrder.id).where(ProductionOrder.save_id == save.id,
                                                    ProductionOrder.model.like(prefix + "%"),
                                                    ProductionOrder.status != "cancelada"))
    produced = count(select(PartLot.id).where(PartLot.save_id == save.id, PartLot.model.like(prefix + "%"))) > 0
    listed = count(select(StoreListing.id).where(StoreListing.save_id == save.id, StoreListing.active,
                                                 StoreListing.model.like(prefix + "%"))) > 0
    store_orders = count(select(StoreOrder.id).where(StoreOrder.save_id == save.id, StoreOrder.model.like(prefix + "%")))
    shipped = count(select(StoreOrder.id).where(StoreOrder.save_id == save.id,
                                                StoreOrder.status.in_(["enviado", "entregue"]))) > 0
    delivered = count(select(StoreOrder.id).where(StoreOrder.save_id == save.id, StoreOrder.status == "entregue")) > 0
    rkeys = ["cat:basico", f"part:{part_key}"]
    ritems = {i["key"]: i for i in research.items(save.niche)}
    rrows = research.rows(db, save)
    done = research.unlocked(db, save)
    research_info = [{"key": k, "name": ritems[k]["name"], "cost": ritems[k]["cost"], "days": ritems[k]["days"],
                      "started": k in rrows or k in done, "done": k in done,
                      "day_done": rrows[k].day_done if k in rrows else None} for k in rkeys]
    materials = []
    have_all, bought_all, eta = True, True, None
    for mat, per in model.materials.items():
        need = round(per * TUTORIAL_QTY, 2)
        have = round(raw_row(db, save, mat).qty, 2)
        trucks = list(db.scalars(select(MaterialDelivery).where(
            MaterialDelivery.save_id == save.id, MaterialDelivery.material == mat, MaterialDelivery.delivered.is_(False))))
        coming = round(sum(t.qty for t in trucks), 2)
        if trucks:
            eta = max(eta or 0, min(t.arrival_day for t in trucks))
        have_all &= have >= need
        bought_all &= have + coming >= need
        materials.append({"key": mat, "name": C.MATERIALS[mat]["name"], "unit": C.MATERIALS[mat]["unit"],
                          "need": need, "have": have, "coming": coming})
    db.rollback()  # raw_row pode ter criado linhas vazias
    return {
        "part": part_key, "part_name": part.name, "model": model.key, "model_name": model.name,
        "machine_type": part.machine, "machine_name": C.MACHINE_TYPES[part.machine]["name"],
        "machine_price": C.machine_price(part.machine, 1), "operators": tier1["operators"],
        "qty": TUTORIAL_QTY, "materials": materials, "research": research_info, "materials_eta": eta, "day": save.day,
        "checks": {
            "research": all(r["started"] for r in research_info),
            "research_done": all(r["done"] for r in research_info),
            "hired": employees >= tier1["operators"],
            "machine": bool(machines),
            "staffed": staffed,
            "materials": bought_all or orders > 0,
            "arrived": have_all or orders > 0,
            "production": orders > 0,
            "produced": produced,
            "listed": listed,
            "ordered": store_orders > 0,
            "shipped": shipped,
            "delivered": delivered,
        },
    }
