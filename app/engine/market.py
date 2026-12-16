"""Mercado de matérias-primas (oligopólio) e valores de mercado dos produtos."""
from __future__ import annotations

import math

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import catalog as C
from ..models import MaterialDelivery, MaterialIndex, PriceHistory, ProductMarket, Save, SupplierPrice
from .common import GameError, add_raw, day_of_month, event, fmt_money, ledger, require_cash

SHOCK_REASONS_UP = [
    "Greve em usina reduz a oferta de {m}",
    "Demanda chinesa aquece o preço de {m}",
    "Tarifa de importação encarece {m}",
    "Falha logística em porto afeta {m}",
]
SHOCK_REASONS_DOWN = [
    "Excesso de estoque derruba o preço de {m}",
    "Nova mina amplia a oferta de {m}",
    "Queda na demanda global barateia {m}",
]


# o mercado reajusta preços só nestes dias do mês (não todo dia), para o jogador não ter que vigiar a cotação
REVISION_DAYS = (1, 11, 21)
MIN_PURCHASE = 1  # evita compras minúsculas que arredondam para R$ 0,00


def is_revision_day(day: int) -> bool:
    return (day - 1) % 30 + 1 in REVISION_DAYS


def next_revision_day(day: int) -> int:
    """Primeiro dia de reajuste depois de `day` (dia absoluto do jogo)."""
    d = day + 1
    while not is_revision_day(d):
        d += 1
    return d


def init_market(db: Session, save: Save) -> None:
    for mat, info in C.MATERIALS.items():
        db.add(MaterialIndex(save_id=save.id, material=mat, index=1.0))
        for sid in C.material_sellers(mat):
            price = round(info["base_price"] * C.SUPPLIERS[sid]["materials"][mat], 2)
            db.add(SupplierPrice(save_id=save.id, supplier=sid, material=mat, price=price))
            db.add(PriceHistory(save_id=save.id, day=save.day, supplier=sid, material=mat, price=price))
    for m in C.niche_models(save.niche):
        db.add(ProductMarket(save_id=save.id, model=m.key, value=m.base_value, drift=1.0))


def update_prices(db: Session, save: Save, rng) -> None:
    indices = {r.material: r for r in db.scalars(select(MaterialIndex).where(MaterialIndex.save_id == save.id))}
    prices = list(db.scalars(select(SupplierPrice).where(SupplierPrice.save_id == save.id)))
    if not is_revision_day(save.day):
        # fora do dia de reajuste o preço fica parado; só registra o histórico do gráfico
        for sp in prices:
            db.add(PriceHistory(save_id=save.id, day=save.day, supplier=sp.supplier, material=sp.material, price=sp.price))
        db.execute(delete(PriceHistory).where(PriceHistory.save_id == save.id, PriceHistory.day < save.day - 120))
        return
    for mat, idx in indices.items():
        # passeio aleatório com reversão à média (um passo equivale a ~10 dias)
        idx.index = round(max(0.5, min(1.8, idx.index + 0.25 * (1 - idx.index) + rng.gauss(0, 0.035))), 4)
        if idx.shock_days > 0:  # duração do choque contada em reajustes (saves antigos contavam em dias)
            idx.shock_days = min(idx.shock_days, 3)
            idx.shock_days -= 1
            if idx.shock_days == 0:
                idx.shock = 0.0
                idx.shock_reason = None
        elif rng.random() < 0.1:
            up = rng.random() < 0.6
            mag = rng.uniform(0.15, 0.30) * (1 if up else -0.7)
            idx.shock = round(mag, 3)
            idx.shock_days = rng.randint(1, 3)
            name = C.MATERIALS[mat]["name"].lower()
            reason = rng.choice(SHOCK_REASONS_UP if up else SHOCK_REASONS_DOWN).format(m=name)
            idx.shock_reason = reason
            event(db, save, "mercado", f"{reason} ({'+' if mag > 0 else ''}{mag * 100:.0f}%).")

    leaders = {mat: C.material_leader(mat) for mat in C.MATERIALS}
    for sp in prices:
        idx = indices[sp.material]
        base = C.MATERIALS[sp.material]["base_price"]
        markup = C.SUPPLIERS[sp.supplier]["materials"][sp.material]
        target = base * (idx.index + idx.shock) * markup
        if leaders[sp.material] == sp.supplier:
            new = target * (1 + rng.gauss(0, 0.01))
        else:  # seguidoras acompanham a líder, sem copiar exatamente
            new = sp.price + (target - sp.price) * 0.8 + sp.price * rng.gauss(0, 0.01)
        sp.price = round(max(base * 0.3, new), 2)
        db.add(PriceHistory(save_id=save.id, day=save.day, supplier=sp.supplier, material=sp.material, price=sp.price))
    db.execute(delete(PriceHistory).where(PriceHistory.save_id == save.id, PriceHistory.day < save.day - 120))


def update_product_values(db: Session, save: Save, rng) -> None:
    if not is_revision_day(save.day):
        return
    idx = {r.material: r.index + r.shock for r in db.scalars(select(MaterialIndex).where(MaterialIndex.save_id == save.id))}
    for pm in db.scalars(select(ProductMarket).where(ProductMarket.save_id == save.id)):
        m = C.PRODUCT_MODELS[pm.model]
        pm.drift = round(max(0.8, min(1.25, pm.drift + 0.3 * (1 - pm.drift) + rng.gauss(0, 0.02))), 4)
        if m.materials:
            base_cost = sum(C.MATERIALS[k]["base_price"] * q for k, q in m.materials.items())
            now_cost = sum(C.MATERIALS[k]["base_price"] * idx.get(k, 1) * q for k, q in m.materials.items())
            mat_factor = 0.6 + 0.4 * (now_cost / base_cost if base_cost else 1)
        else:
            mat_factor = 1.0
        pm.value = round(m.base_value * pm.drift * mat_factor, 2)


def model_values(db: Session, save: Save) -> dict[str, float]:
    return {r.model: r.value for r in db.scalars(select(ProductMarket).where(ProductMarket.save_id == save.id))}


def buy_material(db: Session, save: Save, supplier: str, material: str, qty: float) -> dict:
    if not math.isfinite(qty) or qty < MIN_PURCHASE:
        raise GameError(f"A compra mínima é de {MIN_PURCHASE:g} unidade.")
    sp = db.scalar(select(SupplierPrice).where(
        SupplierPrice.save_id == save.id, SupplierPrice.supplier == supplier, SupplierPrice.material == material))
    if sp is None:
        raise GameError("Esta empresa não vende este material.")
    # desconto progressivo por volume na compra avulsa
    disc = 0.05 if qty >= 2000 else 0.03 if qty >= 1000 else 0.0
    unit = round(sp.price * (1 - disc), 4)
    total = round(unit * qty, 2)
    require_cash(save, total)
    mat = C.MATERIALS[material]
    ledger(db, save, "materia_prima", -total,
           f"Compra de {qty:g} {mat['unit']} de {mat['name']} - {C.SUPPLIERS[supplier]['name']}")
    lead = C.lead_days(supplier, material)
    db.add(MaterialDelivery(save_id=save.id, supplier=supplier, material=material, qty=qty, unit_price=unit,
                            day_ordered=save.day, arrival_day=save.day + lead))
    when = "amanhã" if lead == 1 else f"em {lead} dias"
    return {"total": total, "unit_price": unit, "discount": disc, "lead_days": lead,
            "message": f"Pedido pago ({fmt_money(total)}). O caminhão chega {when}, no dia {day_of_month(save.day + lead)}."}


def process_material_deliveries(db: Session, save: Save) -> None:
    arriving = list(db.scalars(select(MaterialDelivery).where(
        MaterialDelivery.save_id == save.id, MaterialDelivery.delivered.is_(False),
        MaterialDelivery.arrival_day <= save.day)))
    for d in arriving:
        add_raw(db, save, d.material, d.qty, d.unit_price, arrived=True)
        d.delivered = True
        m = C.MATERIALS[d.material]
        event(db, save, "sucesso", f"Chegou: {d.qty:g} {m['unit']} de {m['name']} ({C.SUPPLIERS[d.supplier]['name']}).")
    db.execute(delete(MaterialDelivery).where(MaterialDelivery.save_id == save.id, MaterialDelivery.delivered.is_(True),
                                              MaterialDelivery.arrival_day < save.day - 30))


def pending_deliveries(db: Session, save: Save) -> list[MaterialDelivery]:
    return list(db.scalars(select(MaterialDelivery).where(
        MaterialDelivery.save_id == save.id, MaterialDelivery.delivered.is_(False)).order_by(MaterialDelivery.arrival_day)))
