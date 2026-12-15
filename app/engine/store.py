"""Loja online do jogador: anúncios, geração de pedidos, envios e entregas."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import catalog as C
from ..models import PartLot, Save, StoreListing, StoreOrder
from . import formulas as F
from .common import (GameError, change_reputation, event, fmt_money, ledger, lots_for_model,
                     take_from_lots)
from .market import model_values

SHIP_WINDOW = 5      # dias para despachar o pedido
DELIVERY_WINDOW = 7  # dias para o pedido chegar ao cliente (a Econômica só cabe se despachar logo)
MAX_PENDING_PER_LISTING = 25

CUSTOMER_PREFIX = ["Oficina", "AutoPeças", "Retífica", "Mecânica", "Garagem", "Centro Automotivo", "Distribuidora"]
CUSTOMER_SUFFIX = ["Central", "do Zé", "Turbo", "Express", "Paulista", "Rota 66", "Pit Stop", "Precision", "Nordeste",
                   "Serra", "Boa Vista", "Rápida", "Mineira", "Gaúcha", "Prime"]


def stock_score(db: Session, save: Save, model: str) -> tuple[int, float | None, tuple[float, float, float] | None]:
    lots = lots_for_model(db, save, model)
    total = sum(l.qty for l in lots)
    if not total:
        return 0, None, None
    q = sum(l.qty * l.quality for l in lots) / total
    d = sum(l.qty * l.durability for l in lots) / total
    p = sum(l.qty * l.performance for l in lots) / total
    return total, F.score(q, d, p), (q, d, p)


def reference_value(db: Session, save: Save, model: str, values: dict[str, float] | None = None) -> float:
    """Valor de mercado da unidade considerando os atributos do estoque atual (ou 60% sem estoque)."""
    values = values or model_values(db, save)
    base = values.get(model, C.PRODUCT_MODELS[model].base_value)
    _, sc, attrs = stock_score(db, save, model)
    if attrs is None:
        # sem estoque: usa os atributos do último lote produzido, para o valor não pular quando o estoque zera
        last = db.scalar(select(PartLot).where(PartLot.save_id == save.id, PartLot.model == model)
                         .order_by(PartLot.id.desc()))
        if last is None:
            return round(base * (0.6 + 0.4 * 0.6), 2)
        attrs = (last.quality, last.durability, last.performance)
    return F.market_value(base, *attrs)


def upsert_listing(db: Session, save: Save, model: str, price: float, active: bool) -> StoreListing:
    if model not in C.PRODUCT_MODELS or C.PRODUCT_MODELS[model].part not in C.NICHES[save.niche]["parts"]:
        raise GameError("Modelo inválido para o seu nicho.")
    if price <= 0:
        raise GameError("Preço inválido.")
    lst = db.scalar(select(StoreListing).where(StoreListing.save_id == save.id, StoreListing.model == model))
    if lst is None:
        lst = StoreListing(save_id=save.id, model=model, price=price, active=active)
        db.add(lst)
    else:
        lst.price, lst.active = round(price, 2), active
    return lst


def generate_orders(db: Session, save: Save, rng) -> None:
    values = model_values(db, save)
    listings = list(db.scalars(select(StoreListing).where(StoreListing.save_id == save.id, StoreListing.active)))
    first_sale = not db.scalar(select(func.count()).select_from(StoreOrder).where(StoreOrder.save_id == save.id))
    for lst in listings:
        m = C.PRODUCT_MODELS[lst.model]
        pending = db.scalar(select(func.count()).select_from(StoreOrder).where(
            StoreOrder.save_id == save.id, StoreOrder.model == lst.model, StoreOrder.status == "pendente")) or 0
        if pending >= MAX_PENDING_PER_LISTING:
            continue
        ref = reference_value(db, save, lst.model, values)
        lam_units = F.demand_lambda(m.base_demand, save.reputation, lst.price, ref)
        if first_sale:  # o primeiro cliente aparece rápido: a vitrine nova chama atenção
            lam_units = max(lam_units * 3, 1.2)
        max_qty = 1 if m.is_assembly else max(1, round(9 / m.work))
        mean_qty = (1 + max_qty) / 2
        n_orders = F.poisson(rng, lam_units / mean_qty)
        for _ in range(min(n_orders, MAX_PENDING_PER_LISTING - pending)):
            db.add(StoreOrder(
                save_id=save.id, model=lst.model,
                customer=f"{rng.choice(CUSTOMER_PREFIX)} {rng.choice(CUSTOMER_SUFFIX)}",
                qty=rng.randint(1, max_qty), unit_price=lst.price, day_ordered=save.day,
                ship_by=save.day + SHIP_WINDOW, deliver_by=save.day + DELIVERY_WINDOW,
            ))


def expire_orders(db: Session, save: Save) -> None:
    expired = list(db.scalars(select(StoreOrder).where(
        StoreOrder.save_id == save.id, StoreOrder.status == "pendente", StoreOrder.ship_by < save.day)))
    for o in expired:
        o.status = "cancelado"
        change_reputation(save, -0.8)
    if expired:
        event(db, save, "alerta", f"{len(expired)} pedido(s) da loja cancelado(s) por falta de envio. Reputação caiu.")


def ship_order(db: Session, save: Save, order_id: int, carrier: str, rng) -> dict:
    o = db.get(StoreOrder, order_id)
    if o is None or o.save_id != save.id:
        raise GameError("Pedido não encontrado.")
    if o.status != "pendente":
        raise GameError("Este pedido não está pendente.")
    if carrier not in C.CARRIERS:
        raise GameError("Transportadora inválida.")
    lots = lots_for_model(db, save, o.model)
    if sum(l.qty for l in lots) < o.qty:
        raise GameError("Estoque insuficiente para este pedido.")
    c = C.CARRIERS[carrier]
    value = o.qty * o.unit_price
    freight = F.freight_cost(c, value)
    _, cost, _ = take_from_lots(lots, o.qty)
    o.cost = round(cost, 2)
    o.status, o.carrier, o.freight, o.day_shipped = "enviado", carrier, freight, save.day
    o.arrival_day = save.day + rng.randint(c["min_days"], c["max_days"])
    ledger(db, save, "frete", -freight, f"Frete pedido #{o.id} ({c['name']})")
    days = o.arrival_day - save.day
    return {"message": f"Pedido enviado via {c['name']} (frete {fmt_money(freight)}). "
                       f"Chega em {days} dia(s); o cliente paga {fmt_money(value)} na entrega.",
            "arrival_day": o.arrival_day}


def process_deliveries(db: Session, save: Save) -> None:
    arriving = list(db.scalars(select(StoreOrder).where(
        StoreOrder.save_id == save.id, StoreOrder.status == "enviado", StoreOrder.arrival_day <= save.day)))
    late = 0
    received = 0.0
    for o in arriving:
        o.status = "entregue"
        value = round(o.qty * o.unit_price, 2)
        received += value
        ledger(db, save, "venda_loja", value,
               f"Pedido #{o.id}: {o.qty}x {C.PRODUCT_MODELS[o.model].name} - {o.customer}")
        ledger(db, save, "impostos", -round(value * C.SALES_TAX, 2), f"Impostos sobre o pedido #{o.id}")
        if o.arrival_day > o.deliver_by:
            o.late = True
            late += 1
            change_reputation(save, -0.5)
        else:
            # pedido maior vale mais; sobe rápido no início e devagar no topo
            change_reputation(save, min(0.5, 0.2 + 0.03 * o.qty) * (1 - save.reputation / 110))
    if arriving:
        event(db, save, "sucesso", f"{len(arriving)} pedido(s) entregue(s). Pagamento recebido: {fmt_money(received)}.")
    if late:
        event(db, save, "alerta", f"{late} pedido(s) entregue(s) com atraso. Clientes insatisfeitos.")


def stock_by_model(db: Session, save: Save) -> dict[str, int]:
    rows = db.execute(select(PartLot.model, func.sum(PartLot.qty)).where(
        PartLot.save_id == save.id, PartLot.qty > 0).group_by(PartLot.model)).all()
    return {m: int(q) for m, q in rows}


def unit_costs(db: Session, save: Save) -> dict[str, float]:
    """Custo médio de produção por unidade em estoque (para mostrar o lucro antes de enviar)."""
    rows = db.execute(select(PartLot.model, func.sum(PartLot.qty * PartLot.unit_cost), func.sum(PartLot.qty)).where(
        PartLot.save_id == save.id, PartLot.qty > 0).group_by(PartLot.model)).all()
    return {m: round(float(c) / q, 4) for m, c, q in rows if q}
