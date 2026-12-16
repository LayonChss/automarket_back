"""Fábrica: produção, máquinas e pessoal."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import select

from .. import catalog as C
from ..engine import expenses, factory, research, formulas as F
from ..engine.common import rng_for
from ..models import Candidate, Employee, Machine, ProductionOrder
from ..security import Body, BodyId, PathId
from ..state import game, day_progress

router = APIRouter()


def machine_out(db, s, m: Machine) -> dict:
    staff = factory.machine_staff(db, s, m)
    avail = factory.available(staff, s.day)
    st = factory.staff_stats(avail)
    order = db.scalar(select(ProductionOrder).where(ProductionOrder.machine_id == m.id,
                                                    ProductionOrder.status == "em_producao").order_by(ProductionOrder.id))
    queue = len(list(db.scalars(select(ProductionOrder.id).where(
        ProductionOrder.machine_id == m.id, ProductionOrder.status == "em_producao"))))
    return {"id": m.id, "mtype": m.mtype, "type_name": C.MACHINE_TYPES[m.mtype]["name"], "tier": m.tier,
            "description": C.MACHINE_TYPES[m.mtype]["description"], "makes": makes(s.niche, m.mtype),
            "kw": expenses.machine_kw(m),
            "tier_label": C.MACHINE_TIERS[m.tier]["label"], "precision": m.precision, "volume": m.volume,
            "effective_precision": round(F.effective_precision(m.precision, m.condition), 1),
            "operators": m.operators, "staff_count": len(staff), "staff_available": len(avail),
            "staff": [{"id": e.id, "name": e.name} for e in staff],
            "condition": m.condition, "broken": m.broken, "purchase_price": m.purchase_price,
            "maintenance_cost": F.maintenance_cost(m.purchase_price, m.condition),
            "repair_cost": F.repair_cost(m.purchase_price),
            "resale_value": F.resale_value(m.purchase_price, 50 if m.broken else m.condition),
            "capacity": round(F.daily_capacity(m.volume, m.condition, st["efficiency"], len(avail) / m.operators), 2),
            "current_order": order.id if order else None, "queue": queue}


def makes(niche: str, mtype: str) -> list[str]:
    """Peças do nicho fabricadas neste tipo de máquina."""
    return [C.PARTS[p].name for p in C.NICHES[niche]["parts"] if C.PARTS[p].machine == mtype]


def order_out(o: ProductionOrder) -> dict:
    m = C.PRODUCT_MODELS[o.model]
    return {"id": o.id, "model": o.model, "name": m.name, "part_name": C.PARTS[m.part].name,
            "category_label": C.CATEGORY_LABEL[m.category], "machine_id": o.machine_id, "qty": o.qty,
            "produced": o.produced, "good": o.good, "defects": o.defects,
            "progress": round(min(1.0, o.work_done / (o.qty * m.work)) * 100, 1),
            "status": o.status, "day_started": o.day_started, "day_finished": o.day_finished,
            "unit_cost": round(o.unit_cost, 2), "is_assembly": m.is_assembly}


# ---------------------------------------------------------------- produção
@router.get("/production")
def production():
    with game() as (db, s):
        orders = list(db.scalars(select(ProductionOrder).where(ProductionOrder.save_id == s.id)
                                 .order_by(ProductionOrder.id.desc()).limit(60)))
        out = []
        machines = {m.id: m for m in db.scalars(select(Machine).where(Machine.save_id == s.id))}
        running = set()
        for o in reversed(orders):  # a ordem mais antiga de cada máquina é a que está rodando
            d = order_out(o)
            d["per_day"] = 0.0
            mach = machines.get(o.machine_id)
            if o.status == "em_producao" and mach and mach.id not in running:
                running.add(mach.id)
                if not mach.broken:
                    avail = factory.available(factory.machine_staff(db, s, mach), s.day)
                    st = factory.staff_stats(avail)
                    cap = F.daily_capacity(mach.volume, mach.condition, st["efficiency"], len(avail) / mach.operators)
                    m = C.PRODUCT_MODELS[o.model]
                    d["per_day"] = round(cap / (o.qty * m.work) * 100, 2)
            out.append(d)
        return list(reversed(out))


class Preview(Body):
    model: str
    machine_id: BodyId | None = None
    qty: int = Field(ge=1, le=5000)


@router.post("/production/preview")
def production_preview(body: Preview):
    with game() as (db, s):
        res = factory.preview(db, s, body.model, body.machine_id, body.qty)
        db.rollback()  # preview não altera nada (raw_row pode criar linhas vazias)
        return res


class StartOrder(Body):
    model: str
    machine_id: BodyId
    qty: int = Field(ge=1, le=5000)


@router.post("/production")
def start(body: StartOrder):
    with game() as (db, s):
        o = factory.start_order(db, s, body.model, body.machine_id, body.qty)
        return {"message": f"Ordem #{o.id} iniciada.", "order": order_out(o)}


@router.delete("/production/{order_id}")
def cancel(order_id: PathId):
    with game() as (db, s):
        return factory.cancel_order(db, s, order_id)


# ---------------------------------------------------------------- máquinas
@router.get("/machines")
def machines():
    with game() as (db, s):
        ms = list(db.scalars(select(Machine).where(Machine.save_id == s.id).order_by(Machine.id)))
        shop = [{"mtype": k, "type_name": t["name"], "tier": tier, "tier_label": ti["label"],
                 "price": C.machine_price(k, tier), "precision": ti["precision"], "volume": ti["volume"],
                 "operators": ti["operators"], "wear": ti["wear"],
                 "used_by_niche": any(C.PARTS[p].machine == k for p in C.NICHES[s.niche]["parts"]),
                 "description": t["description"], "makes": makes(s.niche, k),
                 "kw": t["kw"] * ti["kw_mult"]}
                for k, t in C.MACHINE_TYPES.items() for tier, ti in C.MACHINE_TIERS.items()]
        return {"machines": [machine_out(db, s, m) for m in ms], "shop": shop}


class BuyMachine(Body):
    mtype: str = Field(max_length=40)
    tier: int = Field(ge=1, le=9)


@router.post("/machines")
def buy_machine(body: BuyMachine):
    with game() as (db, s):
        m = factory.buy_machine(db, s, body.mtype, body.tier)
        return {"message": f"{C.MACHINE_TYPES[m.mtype]['name']} comprada.", "id": m.id}


@router.post("/machines/{machine_id}/maintain")
def maintain(machine_id: PathId):
    with game() as (db, s):
        return factory.maintain_machine(db, s, machine_id)


@router.post("/machines/{machine_id}/repair")
def repair(machine_id: PathId):
    with game() as (db, s):
        return factory.repair_machine(db, s, machine_id)


@router.post("/machines/{machine_id}/sell")
def sell(machine_id: PathId):
    with game() as (db, s):
        return factory.sell_machine(db, s, machine_id)


# ---------------------------------------------------------------- pessoal
def emp_out(e: Employee, day: int) -> dict:
    return {"id": e.id, "name": e.name, "salary": e.salary, "technical": e.technical, "efficiency": e.efficiency,
            "quality_control": e.quality_control, "machine_id": e.machine_id,
            "training": bool(e.training_until and e.training_until > day),
            "training_until": e.training_until, "training_skill": e.training_skill,
            "day_hired": e.day_hired,
            "training_costs": {k: F.training_cost(getattr(e, k)) for k in factory.SKILLS}}


@router.get("/staff")
def staff():
    with game() as (db, s):
        emps = list(db.scalars(select(Employee).where(Employee.save_id == s.id).order_by(Employee.id)))
        cands = list(db.scalars(select(Candidate).where(Candidate.save_id == s.id)))
        return {"employees": [emp_out(e, s.day) for e in emps],
                "candidates": [{"id": c.id, "name": c.name, "salary": c.salary, "technical": c.technical,
                                "efficiency": c.efficiency, "quality_control": c.quality_control} for c in cands],
                "next_candidates_in": 7 - s.day % 7, "skills": factory.SKILLS,
                "payroll": round(sum(e.salary for e in emps), 2)}


@router.post("/staff/hire/{candidate_id}")
def hire(candidate_id: PathId):
    with game() as (db, s):
        e = factory.hire(db, s, candidate_id)
        return {"message": f"{e.name} contratado(a)."}


@router.post("/staff/{employee_id}/fire")
def fire(employee_id: PathId):
    with game() as (db, s):
        return factory.fire(db, s, employee_id)


class Assign(Body):
    machine_id: BodyId | None = None


@router.post("/staff/{employee_id}/assign")
def assign(employee_id: PathId, body: Assign):
    with game() as (db, s):
        return factory.assign(db, s, employee_id, body.machine_id)


class Train(Body):
    skill: str = Field(max_length=40)


@router.post("/staff/{employee_id}/train")
def train(employee_id: PathId, body: Train):
    with game() as (db, s):
        return factory.train(db, s, employee_id, body.skill, rng_for(s, salt=employee_id))


# ---------------------------------------------------------------- pesquisa
@router.get("/research")
def research_list():
    with game() as (db, s):
        return research.overview(db, s, day_progress())


@router.post("/research/{key}")
def research_start(key: str):
    with game() as (db, s):
        return research.start(db, s, key)
