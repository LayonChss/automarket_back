"""Fábrica: ordens de produção, montagem, máquinas e pessoal."""
from __future__ import annotations

import math

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import catalog as C
from ..models import Candidate, Employee, Machine, PartLot, ProductionOrder, Save
from . import formulas as F
from . import research
from .common import (GameError, add_raw, event, fmt_money, ledger, lots_for_part, raw_row, require_cash,
                     take_from_lots)

SKILLS = {"technical": "Especialização técnica", "efficiency": "Eficiência operacional",
          "quality_control": "Controle de qualidade"}
TRAINING_DAYS = 5


# ---------------------------------------------------------------- helpers
def machine_staff(db: Session, save: Save, machine: Machine) -> list[Employee]:
    return list(db.scalars(select(Employee).where(Employee.save_id == save.id, Employee.machine_id == machine.id)))


def available(emps: list[Employee], day: int) -> list[Employee]:
    return [e for e in emps if not e.training_until or e.training_until <= day]


def staff_stats(emps: list[Employee]) -> dict[str, float]:
    if not emps:
        return {"technical": 0.0, "efficiency": 0.0, "quality_control": 0.0}
    n = len(emps)
    return {k: sum(getattr(e, k) for e in emps) / n for k in SKILLS}


def model_in_niche(save: Save, model_key: str) -> C.ProductModel:
    m = C.PRODUCT_MODELS.get(model_key)
    if m is None or m.part not in C.NICHES[save.niche]["parts"]:
        raise GameError("Modelo não pertence ao seu nicho.")
    return m


def preview(db: Session, save: Save, model_key: str, machine_id: int | None, qty: int) -> dict:
    """Prévia de atributos, custo e tempo para a tela de produção."""
    m = model_in_niche(save, model_key)
    mach = db.get(Machine, machine_id) if machine_id else None
    res: dict = {"model": model_key, "qty": qty, "requirements": [], "ok": True, "problems": []}
    lock = research.model_lock(research.unlocked(db, save), m)
    if lock:
        res["ok"] = False
        res["problems"].append(lock)
    # insumos
    if m.is_assembly:
        for part, per in m.components.items():
            have = sum(l.qty for l in lots_for_part(db, save, part, m.category))
            need = per * qty
            res["requirements"].append({"kind": "peca", "key": part, "name": C.PARTS[part].name,
                                        "need": need, "have": have})
            if have < need:
                res["ok"] = False
                res["problems"].append(f"Faltam {need - have} un. de {C.PARTS[part].name} ({C.CATEGORY_LABEL[m.category]})")
    else:
        cost = 0.0
        for mat, per in m.materials.items():
            row = raw_row(db, save, mat)
            need = round(per * qty, 3)
            cost += need * (row.avg_cost or C.MATERIALS[mat]["base_price"])
            res["requirements"].append({"kind": "material", "key": mat, "name": C.MATERIALS[mat]["name"],
                                        "need": need, "have": round(row.qty, 3), "unit": C.MATERIALS[mat]["unit"]})
            if row.qty < need:
                res["ok"] = False
                res["problems"].append(f"Faltam {need - row.qty:g} {C.MATERIALS[mat]['unit']} de {C.MATERIALS[mat]['name']}")
        res["material_cost"] = round(cost, 2)
    if mach:
        if mach.mtype != m.machine:
            res["ok"] = False
            res["problems"].append(f"Requer máquina do tipo {C.MACHINE_TYPES[m.machine]['name']}.")
        if mach.tier < C.CATEGORY_MIN_TIER[m.category]:
            res["ok"] = False
            res["problems"].append(f"Categoria {C.CATEGORY_LABEL[m.category]} exige máquina nível {C.CATEGORY_MIN_TIER[m.category]}+.")
        emps = available(machine_staff(db, save, mach), save.day)
        st = staff_stats(emps)
        if not emps:
            res["problems"].append("Máquina sem operadores disponíveis — produção ficará parada.")
        q, d, p = F.product_attributes(m.base_quality, m.base_durability, m.base_performance,
                                       mach.precision, mach.condition, st["technical"], st["quality_control"])
        cap = F.daily_capacity(mach.volume, mach.condition, st["efficiency"], len(emps) / mach.operators)
        res["expected"] = {"quality": q, "durability": d, "performance": p,
                           "defect_rate": round(F.defect_rate(st["quality_control"], mach.condition) * 100, 1),
                           "units_per_day": round(cap / m.work, 2),
                           "days": math.ceil(qty * m.work / cap) if cap > 0 else None}
    return res


# ---------------------------------------------------------------- produção
def start_order(db: Session, save: Save, model_key: str, machine_id: int, qty: int) -> ProductionOrder:
    if qty <= 0 or qty > 5000:
        raise GameError("Quantidade inválida.")
    m = model_in_niche(save, model_key)
    mach = db.get(Machine, machine_id)
    if mach is None or mach.save_id != save.id:
        raise GameError("Máquina não encontrada.")
    pv = preview(db, save, model_key, machine_id, qty)
    blocking = [p for p in pv["problems"] if "sem operadores" not in p]
    if blocking:
        raise GameError(" ".join(blocking))
    comp_info = None
    if m.is_assembly:
        total_cost, attrs_sum, n_parts, used = 0.0, [0.0, 0.0, 0.0], 0, {}
        for part, per in m.components.items():
            lots = lots_for_part(db, save, part, m.category)
            used[part] = lots[0].model if lots else f"{part}:{m.category}:0"
            taken, cost, attrs = take_from_lots(lots, per * qty)
            total_cost += cost
            for i in range(3):
                attrs_sum[i] += attrs[i] * taken
            n_parts += taken
        unit_cost = total_cost / qty
        comp_info = {"attrs": [round(a / n_parts, 2) for a in attrs_sum], "used": used}
    else:
        cost = 0.0
        for mat, per in m.materials.items():
            row = raw_row(db, save, mat)
            need = per * qty
            cost += need * row.avg_cost
            row.qty = round(row.qty - need, 3)
            if row.qty <= 1e-6:  # estoque zerado: não fica "preço médio" de algo que acabou
                row.qty, row.avg_cost = 0.0, 0.0
        unit_cost = cost / qty
    order = ProductionOrder(save_id=save.id, model=model_key, machine_id=machine_id, qty=qty,
                            unit_cost=round(unit_cost, 4), component_attrs=comp_info, day_started=save.day)
    db.add(order)
    db.flush()
    return order


def cancel_order(db: Session, save: Save, order_id: int) -> dict:
    o = db.get(ProductionOrder, order_id)
    if o is None or o.save_id != save.id or o.status != "em_producao":
        raise GameError("Ordem não encontrada ou já finalizada.")
    m = C.PRODUCT_MODELS[o.model]
    remaining = o.qty - o.produced
    if m.is_assembly and o.component_attrs:
        q, d, p = o.component_attrs["attrs"]
        for part, per in m.components.items():
            n = per * remaining
            if n > 0:
                db.add(PartLot(save_id=save.id, model=o.component_attrs["used"][part], qty=n, quality=q,
                               durability=d, performance=p,
                               unit_cost=round(o.unit_cost / sum(m.components.values()), 2),
                               day_created=save.day, produced_total=n))
    else:
        for mat, per in m.materials.items():
            row = raw_row(db, save, mat)
            add_raw(db, save, mat, per * remaining, row.avg_cost or C.MATERIALS[mat]["base_price"])
    o.status = "cancelada"
    o.day_finished = save.day
    return {"message": f"Ordem cancelada. Insumos de {remaining} unidade(s) devolvidos ao estoque."}


def advance_production(db: Session, save: Save, rng, frac: float = 1.0) -> set[int]:
    """Avança as ordens por `frac` de dia (o servidor chama várias vezes por dia, então a produção
    corre de forma contínua). Devolve os ids das máquinas que trabalharam (consumo de energia)."""
    running: set[int] = set()
    machines = list(db.scalars(select(Machine).where(Machine.save_id == save.id)))
    for mach in machines:
        order = db.scalar(select(ProductionOrder).where(
            ProductionOrder.save_id == save.id, ProductionOrder.machine_id == mach.id,
            ProductionOrder.status == "em_producao").order_by(ProductionOrder.id))
        if order is None or mach.broken:
            continue
        emps = available(machine_staff(db, save, mach), save.day)
        if not emps:
            continue
        running.add(mach.id)
        m = C.PRODUCT_MODELS[order.model]
        st = staff_stats(emps)
        ratio = len(emps) / mach.operators
        cap = F.daily_capacity(mach.volume, mach.condition, st["efficiency"], ratio)
        order.work_done += cap * frac
        total_units = min(order.qty, int(order.work_done / m.work + 1e-9))
        new_units = total_units - order.produced
        if new_units > 0:
            attrs = F.product_attributes(m.base_quality, m.base_durability, m.base_performance,
                                         mach.precision, mach.condition, st["technical"], st["quality_control"])
            if m.is_assembly and order.component_attrs:
                attrs = F.assembly_attributes(tuple(order.component_attrs["attrs"]), attrs)
            defects = F.binomial(rng, new_units, F.defect_rate(st["quality_control"], mach.condition))
            good = new_units - defects
            order.produced = total_units
            order.good += good
            order.defects += defects
            if good > 0:
                _add_to_lot(db, save, order, good, attrs)
        # desgaste e quebra
        mach.condition = round(max(0.0, mach.condition - C.MACHINE_TIERS[mach.tier]["wear"] * min(1, ratio) * frac), 3)
        if rng.random() < F.breakdown_chance(mach.condition) * frac:
            mach.broken = True
            event(db, save, "alerta", f"{C.MACHINE_TYPES[mach.mtype]['name']} quebrou! Repare para retomar a produção.")
        if order.produced >= order.qty:
            order.status = "concluida"
            order.day_finished = save.day
            event(db, save, "sucesso",
                  f"Produção concluída: {order.good}x {m.name} ({order.defects} defeituosa(s) descartada(s)).")
    return running


def _add_to_lot(db: Session, save: Save, order: ProductionOrder, good: int, attrs: tuple[float, float, float]) -> None:
    lot = db.get(PartLot, order.lot_id) if order.lot_id else None
    q, d, p = attrs
    # o custo das defeituosas é absorvido pelas boas
    unit_cost = round(order.unit_cost * order.produced / max(order.good, 1), 4)
    if lot is None:
        lot = PartLot(save_id=save.id, model=order.model, qty=good, quality=q, durability=d, performance=p,
                      unit_cost=unit_cost, day_created=save.day, produced_total=good)
        db.add(lot)
        db.flush()
        order.lot_id = lot.id
        return
    n0 = lot.produced_total
    n = n0 + good
    lot.quality = round((lot.quality * n0 + q * good) / n, 1)
    lot.durability = round((lot.durability * n0 + d * good) / n, 1)
    lot.performance = round((lot.performance * n0 + p * good) / n, 1)
    lot.qty += good
    lot.produced_total = n
    lot.unit_cost = unit_cost


# ---------------------------------------------------------------- máquinas
def buy_machine(db: Session, save: Save, mtype: str, tier: int) -> Machine:
    if mtype not in C.MACHINE_TYPES or tier not in C.MACHINE_TIERS:
        raise GameError("Máquina inválida.")
    price = C.machine_price(mtype, tier)
    require_cash(save, price)
    t = C.MACHINE_TIERS[tier]
    mach = Machine(save_id=save.id, mtype=mtype, tier=tier, precision=t["precision"], volume=t["volume"],
                   operators=t["operators"], condition=100, purchase_price=price, day_bought=save.day)
    db.add(mach)
    db.flush()
    ledger(db, save, "maquinas", -price, f"Compra: {C.MACHINE_TYPES[mtype]['name']} {t['label']}")
    # funcionários sem posto vão direto para a máquina nova
    idle = db.scalars(select(Employee).where(Employee.save_id == save.id, Employee.machine_id.is_(None))
                      .order_by(Employee.id)).all()
    for e in idle[:mach.operators]:
        e.machine_id = mach.id
    return mach


def _own_machine(db: Session, save: Save, machine_id: int) -> Machine:
    mach = db.get(Machine, machine_id)
    if mach is None or mach.save_id != save.id:
        raise GameError("Máquina não encontrada.")
    return mach


def maintain_machine(db: Session, save: Save, machine_id: int) -> dict:
    mach = _own_machine(db, save, machine_id)
    if mach.broken:
        raise GameError("Máquina quebrada: faça o reparo primeiro.")
    if mach.condition >= 99.5:
        raise GameError("Máquina já está em condição máxima.")
    cost = F.maintenance_cost(mach.purchase_price, mach.condition)
    require_cash(save, cost)
    ledger(db, save, "manutencao", -cost, f"Manutenção: {C.MACHINE_TYPES[mach.mtype]['name']}")
    mach.condition = 100
    return {"message": f"Manutenção feita por {fmt_money(cost)}."}


def repair_machine(db: Session, save: Save, machine_id: int) -> dict:
    mach = _own_machine(db, save, machine_id)
    if not mach.broken:
        raise GameError("A máquina não está quebrada.")
    cost = F.repair_cost(mach.purchase_price)
    require_cash(save, cost)
    ledger(db, save, "manutencao", -cost, f"Reparo: {C.MACHINE_TYPES[mach.mtype]['name']}")
    mach.broken = False
    mach.condition = max(mach.condition, 60)
    return {"message": f"Máquina reparada por {fmt_money(cost)}."}


def sell_machine(db: Session, save: Save, machine_id: int) -> dict:
    mach = _own_machine(db, save, machine_id)
    busy = db.scalar(select(ProductionOrder).where(ProductionOrder.machine_id == mach.id,
                                                   ProductionOrder.status == "em_producao"))
    if busy:
        raise GameError("Cancele ou conclua as ordens desta máquina antes de vendê-la.")
    value = F.resale_value(mach.purchase_price, 50 if mach.broken else mach.condition)
    for e in machine_staff(db, save, mach):
        e.machine_id = None
    ledger(db, save, "venda_ativos", value, f"Venda: {C.MACHINE_TYPES[mach.mtype]['name']}")
    db.delete(mach)
    return {"message": f"Máquina vendida por {fmt_money(value)}."}


# ---------------------------------------------------------------- pessoal
def generate_candidates(db: Session, save: Save, rng, n: int = 6) -> None:
    for c in db.scalars(select(Candidate).where(Candidate.save_id == save.id)):
        db.delete(c)
    for _ in range(n):
        level = rng.choice([30, 40, 50, 55, 65, 75])
        skills = [round(F.clamp(rng.gauss(level, 10), 10, 95), 1) for _ in range(3)]
        db.add(Candidate(save_id=save.id, name=f"{rng.choice(C.FIRST_NAMES)} {rng.choice(C.LAST_NAMES)}",
                         technical=skills[0], efficiency=skills[1], quality_control=skills[2],
                         salary=F.candidate_salary(*skills)))


def hire(db: Session, save: Save, candidate_id: int) -> Employee:
    c = db.get(Candidate, candidate_id)
    if c is None or c.save_id != save.id:
        raise GameError("Candidato não encontrado.")
    e = Employee(save_id=save.id, name=c.name, salary=c.salary, technical=c.technical, efficiency=c.efficiency,
                 quality_control=c.quality_control, day_hired=save.day)
    db.add(e)
    db.delete(c)
    db.flush()
    # aloca na primeira máquina com vaga
    for mach in db.scalars(select(Machine).where(Machine.save_id == save.id).order_by(Machine.id)):
        if len(machine_staff(db, save, mach)) < mach.operators:
            e.machine_id = mach.id
            break
    event(db, save, "info", f"{e.name} foi contratado(a) com salário de {fmt_money(e.salary)}/mês.")
    return e


def fire(db: Session, save: Save, employee_id: int) -> dict:
    e = _own_employee(db, save, employee_id)
    severance = e.salary
    ledger(db, save, "salarios", -severance, f"Rescisão de {e.name}")
    db.delete(e)
    return {"message": f"{e.name} demitido(a). Rescisão: {fmt_money(severance)}."}


def _own_employee(db: Session, save: Save, employee_id: int) -> Employee:
    e = db.get(Employee, employee_id)
    if e is None or e.save_id != save.id:
        raise GameError("Funcionário não encontrado.")
    return e


def assign(db: Session, save: Save, employee_id: int, machine_id: int | None) -> dict:
    e = _own_employee(db, save, employee_id)
    if machine_id is None:
        e.machine_id = None
        return {"message": f"{e.name} está sem posto."}
    mach = _own_machine(db, save, machine_id)
    current = [x for x in machine_staff(db, save, mach) if x.id != e.id]
    if len(current) >= mach.operators:
        raise GameError(f"Esta máquina comporta no máximo {mach.operators} operadores.")
    e.machine_id = mach.id
    return {"message": f"{e.name} alocado(a) na {C.MACHINE_TYPES[mach.mtype]['name']}."}


def train(db: Session, save: Save, employee_id: int, skill: str, rng) -> dict:
    if skill not in SKILLS:
        raise GameError("Habilidade inválida.")
    e = _own_employee(db, save, employee_id)
    if e.training_until and e.training_until > save.day:
        raise GameError("Funcionário já está em treinamento.")
    cur = getattr(e, skill)
    if cur >= 99:
        raise GameError("Habilidade já está no máximo.")
    cost = F.training_cost(cur)
    require_cash(save, cost)
    ledger(db, save, "treinamento", -cost, f"Treinamento de {SKILLS[skill]} - {e.name}")
    e.training_until = save.day + TRAINING_DAYS
    e.training_skill = skill
    e.training_gain = F.training_gain(cur, rng.uniform(5, 15))
    return {"message": f"{e.name} em treinamento por {TRAINING_DAYS} dias ({fmt_money(cost)})."}


def finish_trainings(db: Session, save: Save) -> None:
    for e in db.scalars(select(Employee).where(Employee.save_id == save.id, Employee.training_until <= save.day)):
        if e.training_skill:
            setattr(e, e.training_skill, round(min(100.0, getattr(e, e.training_skill) + e.training_gain), 1))
            e.salary = round(e.salary + e.training_gain * 25, -1)
            event(db, save, "sucesso",
                  f"{e.name} concluiu o treinamento: +{e.training_gain:g} em {SKILLS[e.training_skill]}.")
        e.training_until, e.training_skill, e.training_gain = None, None, 0
