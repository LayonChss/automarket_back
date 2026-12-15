from __future__ import annotations

import random

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Event, Ledger, PartLot, RawStock, Save


class GameError(Exception):
    """Erro de regra de jogo; vira HTTP 400 com a mensagem para o jogador."""


def rng_for(save: Save, salt: int = 0) -> random.Random:
    return random.Random(save.seed * 1_000_003 + save.day * 7919 + salt)


def ledger(db: Session, save: Save, category: str, amount: float, description: str) -> None:
    amount = round(amount, 2)
    save.cash = round(save.cash + amount, 2)
    db.add(Ledger(save_id=save.id, day=save.day, category=category, amount=amount, description=description))


def require_cash(save: Save, amount: float) -> None:
    if save.cash < amount:
        raise GameError(f"Caixa insuficiente: necessário {fmt_money(amount)}, disponível {fmt_money(save.cash)}.")


def event(db: Session, save: Save, kind: str, message: str) -> None:
    db.add(Event(save_id=save.id, day=save.day, kind=kind, message=message))


def change_reputation(save: Save, delta: float) -> None:
    save.reputation = round(max(0.0, min(100.0, save.reputation + delta)), 2)


def day_of_month(day: int) -> int:
    """Meses de 30 dias: o dia absoluto 33 é o dia 3 do mês seguinte."""
    return (day - 1) % 30 + 1


def fmt_money(v: float) -> str:
    s = f"{abs(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{'-' if v < 0 else ''}R$ {s}"


# ---------------------------------------------------------------- estoque
def raw_row(db: Session, save: Save, material: str) -> RawStock:
    row = db.scalar(select(RawStock).where(RawStock.save_id == save.id, RawStock.material == material))
    if row is None:
        row = RawStock(save_id=save.id, material=material, qty=0, avg_cost=0)
        db.add(row)
        db.flush()
    return row


def add_raw(db: Session, save: Save, material: str, qty: float, unit_cost: float, arrived: bool = False) -> None:
    row = raw_row(db, save, material)
    if arrived:
        row.new_qty = round((row.new_qty or 0) + qty, 3)
    total = row.qty + qty
    if total > 0:
        row.avg_cost = round((row.qty * row.avg_cost + qty * unit_cost) / total, 4)
    row.qty = round(total, 3)


def lots_for_part(db: Session, save: Save, part: str, category: str) -> list[PartLot]:
    prefix = f"{part}:{category}:"
    return list(db.scalars(
        select(PartLot)
        .where(PartLot.save_id == save.id, PartLot.model.like(prefix + "%"), PartLot.qty > 0)
        .order_by(PartLot.day_created, PartLot.id)
    ))


def lots_for_model(db: Session, save: Save, model: str) -> list[PartLot]:
    return list(db.scalars(
        select(PartLot)
        .where(PartLot.save_id == save.id, PartLot.model == model, PartLot.qty > 0)
        .order_by(PartLot.day_created, PartLot.id)
    ))


def take_from_lots(lots: list[PartLot], qty: int) -> tuple[int, float, tuple[float, float, float]]:
    """Retira até `qty` unidades dos lotes (FIFO). Retorna (retirado, custo total, atributos médios)."""
    taken, cost, sq, sd, sp = 0, 0.0, 0.0, 0.0, 0.0
    for lot in lots:
        if taken >= qty:
            break
        n = min(lot.qty, qty - taken)
        lot.qty -= n
        taken += n
        cost += n * lot.unit_cost
        sq += n * lot.quality
        sd += n * lot.durability
        sp += n * lot.performance
    if taken == 0:
        return 0, 0.0, (0.0, 0.0, 0.0)
    return taken, cost, (sq / taken, sd / taken, sp / taken)
