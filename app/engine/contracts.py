"""Contratos com fornecedores (compra fixa) e montadoras (venda por cota), e penalidades."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import catalog as C
from ..models import AutomakerContract, AutomakerOffer, Penalty, Save, SupplierContract, SupplierPrice
from . import formulas as F
from .common import (GameError, add_raw, change_reputation, event, fmt_money, ledger, lots_for_part,
                     take_from_lots)
from .market import model_values

SUPPLIER_VOLUMES = [200, 500, 1000]
SUPPLIER_MONTHS = [3, 6]
MONTH = 30


def require_reputation(save: Save) -> None:
    if save.reputation < C.CONTRACTS_MIN_REPUTATION:
        raise GameError(f"Contratos são liberados com {C.CONTRACTS_MIN_REPUTATION:g} de reputação. "
                        f"A sua é {save.reputation:.1f}: venda e entregue no prazo pela loja para crescer.")


# ---------------------------------------------------------------- penalidades
def penalize(db: Session, save: Save, kind: str, contract_id: int, counterparty: str, reason: str,
             amount: float, rep_loss: float) -> None:
    amount = round(amount, 2)
    db.add(Penalty(save_id=save.id, contract_kind=kind, contract_id=contract_id, counterparty=counterparty,
                   reason=reason, amount=amount, reputation_loss=rep_loss, day=save.day))
    if amount:
        ledger(db, save, "penalidades", -amount, f"Multa contratual - {counterparty}: {reason}")
    change_reputation(save, -rep_loss)
    event(db, save, "alerta", f"Penalidade de {fmt_money(amount)} ({counterparty}): {reason}")


# ---------------------------------------------------------------- fornecedores
def supplier_offers(db: Session, save: Save) -> list[dict]:
    out = []
    for sp in db.scalars(select(SupplierPrice).where(SupplierPrice.save_id == save.id)):
        tiers = []
        for vi, vol in enumerate(SUPPLIER_VOLUMES):
            for months in SUPPLIER_MONTHS:
                disc = F.supplier_discount(vi, months)
                unit = round(sp.price * (1 - disc), 2)
                tiers.append({"volume_tier": vi, "monthly_volume": vol, "months": months, "discount": disc,
                              "unit_price": unit, "monthly_cost": round(unit * vol, 2)})
        out.append({"supplier": sp.supplier, "supplier_name": C.SUPPLIERS[sp.supplier]["name"],
                    "material": sp.material, "material_name": C.MATERIALS[sp.material]["name"],
                    "unit": C.MATERIALS[sp.material]["unit"], "market_price": sp.price, "tiers": tiers})
    return out


def sign_supplier(db: Session, save: Save, supplier: str, material: str, volume_tier: int, months: int) -> SupplierContract:
    require_reputation(save)
    if volume_tier not in range(len(SUPPLIER_VOLUMES)) or months not in SUPPLIER_MONTHS:
        raise GameError("Condições inválidas.")
    sp = db.scalar(select(SupplierPrice).where(SupplierPrice.save_id == save.id, SupplierPrice.supplier == supplier,
                                               SupplierPrice.material == material))
    if sp is None:
        raise GameError("Esta empresa não fornece este material.")
    dup = db.scalar(select(SupplierContract).where(
        SupplierContract.save_id == save.id, SupplierContract.supplier == supplier,
        SupplierContract.material == material, SupplierContract.status == "ativo"))
    if dup:
        raise GameError("Você já tem um contrato ativo deste material com esta empresa.")
    vol = SUPPLIER_VOLUMES[volume_tier]
    unit = round(sp.price * (1 - F.supplier_discount(volume_tier, months)), 2)
    if save.cash < unit * vol:
        raise GameError(f"Caixa insuficiente para a primeira entrega ({fmt_money(unit * vol)}).")
    c = SupplierContract(save_id=save.id, supplier=supplier, material=material, monthly_volume=vol,
                         unit_price=unit, months=months, day_signed=save.day, next_delivery=save.day)
    db.add(c)
    db.flush()
    _deliver_supplier(db, save, c)
    event(db, save, "info", f"Contrato #{c.id} assinado com {C.SUPPLIERS[supplier]['name']}: "
                            f"{vol:g} {C.MATERIALS[material]['unit']}/mês de {C.MATERIALS[material]['name']} por {months} meses.")
    return c


def _deliver_supplier(db: Session, save: Save, c: SupplierContract) -> None:
    total = round(c.unit_price * c.monthly_volume, 2)
    name = C.SUPPLIERS[c.supplier]["name"]
    if save.cash < total:
        remaining = (c.months - c.deliveries_done) * total
        c.status, c.day_closed = "rompido", save.day
        penalize(db, save, "fornecedor", c.id, name, "Falta de pagamento na entrega mensal — contrato rompido",
                 remaining * 0.2, 5)
        return
    ledger(db, save, "materia_prima", -total,
           f"Contrato #{c.id}: {c.monthly_volume:g} {C.MATERIALS[c.material]['unit']} de {C.MATERIALS[c.material]['name']} - {name}")
    add_raw(db, save, c.material, c.monthly_volume, c.unit_price, arrived=True)
    c.deliveries_done += 1
    c.next_delivery = save.day + MONTH
    if c.deliveries_done >= c.months:
        c.status, c.day_closed = "concluido", save.day
        event(db, save, "sucesso", f"Contrato de fornecimento #{c.id} com {name} concluído.")


def process_supplier_contracts(db: Session, save: Save) -> None:
    for c in db.scalars(select(SupplierContract).where(
            SupplierContract.save_id == save.id, SupplierContract.status == "ativo",
            SupplierContract.next_delivery <= save.day)):
        _deliver_supplier(db, save, c)


def cancel_supplier(db: Session, save: Save, contract_id: int) -> dict:
    c = db.get(SupplierContract, contract_id)
    if c is None or c.save_id != save.id or c.status != "ativo":
        raise GameError("Contrato não encontrado ou inativo.")
    remaining = (c.months - c.deliveries_done) * c.unit_price * c.monthly_volume
    c.status, c.day_closed = "cancelado", save.day
    penalize(db, save, "fornecedor", c.id, C.SUPPLIERS[c.supplier]["name"],
             "Quebra antecipada de contrato de fornecimento", remaining * 0.3, 3)
    return {"message": f"Contrato cancelado. Multa de {fmt_money(remaining * 0.3)}."}


# ---------------------------------------------------------------- montadoras
MIN_RANGES = {"basico": (38, 52), "executivo": (52, 68), "esportivo": (68, 84)}


def _producible(db: Session, save: Save) -> dict[tuple[str, str], tuple[float, float, float, float]]:
    """(peça, categoria) que o jogador já consegue fazer -> (q, d, p esperados, unidades/dia da melhor máquina)."""
    from ..models import Machine
    from . import research
    done = research.unlocked(db, save)
    machines = list(db.scalars(select(Machine).where(Machine.save_id == save.id)))
    out = {}
    for pk in C.NICHES[save.niche]["parts"]:
        for cat in C.CATEGORIES:
            m = C.PRODUCT_MODELS[f"{pk}:{cat}:0"]
            if research.model_lock(done, m):
                continue
            ok = [x for x in machines if x.mtype == m.machine and x.tier >= C.CATEGORY_MIN_TIER[cat]]
            if not ok:
                continue
            best = max(ok, key=lambda x: x.precision)
            attrs = F.product_attributes(m.base_quality, m.base_durability, m.base_performance,
                                         best.precision, 85, 50, 50)
            out[(pk, cat)] = (*attrs, best.volume / m.work)
    return out


def generate_automaker_offers(db: Session, save: Save, rng) -> None:
    from . import research
    for o in db.scalars(select(AutomakerOffer).where(AutomakerOffer.save_id == save.id,
                                                     AutomakerOffer.expires_day <= save.day)):
        db.delete(o)
    existing = list(db.scalars(select(AutomakerOffer).where(AutomakerOffer.save_id == save.id)))
    target = 3 + int(save.reputation / 25)
    values = model_values(db, save)
    parts = C.NICHES[save.niche]["parts"]
    can = _producible(db, save)
    done = research.unlocked(db, save)
    # pares (peça, categoria) com peso: o que o jogador já produz pesa muito mais
    pairs, weights = [], []
    for p in parts:
        for cat in C.CATEGORIES:
            w = 0.6 if (p, cat) not in can and research.model_lock(done, C.PRODUCT_MODELS[f"{p}:{cat}:0"]) else 2.0
            if (p, cat) in can:
                w = 8.0
            if C.PARTS[p].is_assembly:
                w *= 0.35
            pairs.append((p, cat))
            weights.append(w)
    have_doable = sum(1 for o in existing if (o.part, o.category) in can)
    for i in range(max(0, target - len(existing))):
        # garante 1-2 ofertas do que o jogador já consegue produzir
        if can and have_doable < 2:
            part, cat = rng.choice(sorted(can))
            have_doable += 1
        else:
            part, cat = rng.choices(pairs, weights=weights)[0]
        focused = [k for k, a in C.AUTOMAKERS.items() if a["focus"] == cat]
        am_key = rng.choice(focused) if focused and rng.random() < 0.8 else rng.choice(list(C.AUTOMAKERS))
        mk = f"{part}:{cat}:0"
        m = C.PRODUCT_MODELS[mk]
        if (part, cat) in can:
            # mínimos que a fábrica atual alcança e cota perto da capacidade da máquina
            q, d, p_, per_day = can[(part, cat)]
            mins = [round(v * rng.uniform(0.82, 0.97)) for v in (q, d, p_)]
            qty = max(5, round(per_day * 30 * rng.uniform(0.2, 0.4) / 5) * 5) if not m.is_assembly else max(2, round(per_day * 30 * rng.uniform(0.2, 0.4)))
        else:
            lo, hi = MIN_RANGES[cat]
            mins = [round(rng.uniform(lo, hi)) for _ in range(3)]
            mins[rng.randrange(3)] += 6  # um atributo é prioridade da montadora
            daily = sum(C.PRODUCT_MODELS[f"{part}:{cat}:{i}"].base_demand for i in range(2))
            qty = max(5, round(daily * 30 * rng.uniform(0.25, 0.55) / 5) * 5) if not m.is_assembly else max(2, round(daily * 30 * rng.uniform(0.3, 0.6)))
        mv = values.get(mk, m.base_value) * (0.6 + 0.4 * sum(mins) / 300)
        price = round(mv * rng.uniform(1.08, 1.25) * (0.9 + 0.2 * save.reputation / 100), 2)
        db.add(AutomakerOffer(save_id=save.id, automaker=am_key, part=part, category=cat, qty_per_period=qty,
                              periods=rng.randint(2, 4), period_days=MONTH, min_quality=mins[0],
                              min_durability=mins[1], min_performance=mins[2], unit_price=price,
                              expires_day=save.day + rng.randint(10, 20)))


def sign_automaker(db: Session, save: Save, offer_id: int) -> AutomakerContract:
    require_reputation(save)
    o = db.get(AutomakerOffer, offer_id)
    if o is None or o.save_id != save.id:
        raise GameError("Oferta não encontrada ou expirada.")
    c = AutomakerContract(save_id=save.id, automaker=o.automaker, part=o.part, category=o.category,
                          qty_per_period=o.qty_per_period, periods=o.periods, period_days=o.period_days,
                          min_quality=o.min_quality, min_durability=o.min_durability,
                          min_performance=o.min_performance, unit_price=o.unit_price, day_signed=save.day,
                          period_end=save.day + o.period_days)
    db.add(c)
    db.delete(o)
    db.flush()
    event(db, save, "info", f"Contrato #{c.id} assinado com {C.AUTOMAKERS[c.automaker]['name']}: "
                            f"{c.qty_per_period}x {C.PARTS[c.part].name} {C.CATEGORY_LABEL[c.category]} por período.")
    return c


def eligible_lots(db: Session, save: Save, c: AutomakerContract):
    return [l for l in lots_for_part(db, save, c.part, c.category)
            if l.quality >= c.min_quality and l.durability >= c.min_durability and l.performance >= c.min_performance]


def deliver_automaker(db: Session, save: Save, contract_id: int, qty: int) -> dict:
    c = db.get(AutomakerContract, contract_id)
    if c is None or c.save_id != save.id or c.status != "ativo":
        raise GameError("Contrato não encontrado ou inativo.")
    remaining = c.qty_per_period - c.delivered_period
    if remaining <= 0:
        raise GameError("A cota deste período já foi cumprida.")
    lots = eligible_lots(db, save, c)
    available = sum(l.qty for l in lots)
    if available <= 0:
        raise GameError("Nenhum lote em estoque atende aos requisitos mínimos deste contrato.")
    n = min(qty, remaining, available)
    if n <= 0:
        raise GameError("Quantidade inválida.")
    take_from_lots(lots, n)
    c.delivered_period += n
    c.delivered_total += n
    value = n * c.unit_price
    ledger(db, save, "venda_contrato", value,
           f"Contrato #{c.id}: {n}x {C.PARTS[c.part].name} - {C.AUTOMAKERS[c.automaker]['name']}")
    ledger(db, save, "impostos", -round(value * C.SALES_TAX, 2), f"Impostos sobre a entrega do contrato #{c.id}")
    return {"message": f"{n} unidade(s) entregue(s). Receita {fmt_money(value)}.", "delivered": n}


def process_automaker_contracts(db: Session, save: Save) -> None:
    for c in db.scalars(select(AutomakerContract).where(
            AutomakerContract.save_id == save.id, AutomakerContract.status == "ativo",
            AutomakerContract.period_end <= save.day)):
        name = C.AUTOMAKERS[c.automaker]["name"]
        shortfall = c.qty_per_period - c.delivered_period
        if shortfall > 0:
            penalize(db, save, "montadora", c.id, name,
                     f"Cota do período {c.current_period} não cumprida ({c.delivered_period}/{c.qty_per_period})",
                     shortfall * c.unit_price * 0.5, round(2 + 6 * shortfall / c.qty_per_period, 1))
        if c.current_period >= c.periods:
            c.status, c.day_closed = "concluido", save.day
            if c.delivered_total >= c.qty_per_period * c.periods:
                change_reputation(save, 2)
                event(db, save, "sucesso", f"Contrato #{c.id} com {name} concluído com sucesso! Reputação +2.")
            else:
                event(db, save, "info", f"Contrato #{c.id} com {name} encerrado.")
        else:
            c.current_period += 1
            c.period_end += c.period_days
            c.delivered_period = 0


def cancel_automaker(db: Session, save: Save, contract_id: int) -> dict:
    c = db.get(AutomakerContract, contract_id)
    if c is None or c.save_id != save.id or c.status != "ativo":
        raise GameError("Contrato não encontrado ou inativo.")
    remaining = c.qty_per_period * c.periods - c.delivered_total
    fine = remaining * c.unit_price * 0.25
    c.status, c.day_closed = "cancelado", save.day
    penalize(db, save, "montadora", c.id, C.AUTOMAKERS[c.automaker]["name"],
             "Quebra antecipada de contrato de fornecimento à montadora", fine, 8)
    return {"message": f"Contrato rompido. Multa de {fmt_money(fine)} e reputação -8."}
