"""Processa um dia de jogo, em ordem fixa."""
from __future__ import annotations

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import catalog as C
from ..models import CashSnapshot, Event, Machine, PartLot, RawStock, Save
from . import contracts, expenses, factory, market, research, store
from .common import event, fmt_money, ledger, rng_for

BANKRUPTCY_LIMIT = -150_000
OVERDRAFT_DAILY_RATE = 0.002


def inventory_value(db: Session, save: Save) -> float:
    raw = db.scalar(select(func.coalesce(func.sum(RawStock.qty * RawStock.avg_cost), 0)).where(RawStock.save_id == save.id))
    parts = db.scalar(select(func.coalesce(func.sum(PartLot.qty * PartLot.unit_cost), 0)).where(PartLot.save_id == save.id))
    return round(float(raw or 0) + float(parts or 0), 2)


def snapshot(db: Session, save: Save) -> None:
    db.add(CashSnapshot(save_id=save.id, day=save.day, cash=save.cash, reputation=save.reputation,
                        inventory_value=inventory_value(db, save)))


def run_partial(db: Session, save: Save, frac: float, salt: int = 0) -> None:
    """Fração de dia: só a produção e a energia, para a barra de progresso andar de verdade."""
    if save.bankrupt or frac <= 0:
        return
    running = factory.advance_production(db, save, rng_for(save, salt=101 + salt), frac)
    expenses.accrue_energy(db, save, running, frac)


def run_tick(db: Session, save: Save, produce: bool = True) -> None:
    """Vira o dia. Com produce=False a produção já foi feita aos poucos por run_partial."""
    if save.bankrupt:
        return
    save.day += 1
    rng = rng_for(save)

    market.update_prices(db, save, rng)                  # 2. oligopólio
    market.update_product_values(db, save, rng)
    contracts.process_supplier_contracts(db, save)       # 3. entregas de fornecedores
    factory.finish_trainings(db, save)                   # 5a. treinamentos
    research.process(db, save)                           # 5b. pesquisas concluídas
    market.process_material_deliveries(db, save)         # 3b. caminhões de matéria-prima
    if produce:                                          # 4/5. produção, desgaste e quebras
        running = factory.advance_production(db, save, rng)
        expenses.accrue_energy(db, save, running)
    store.expire_orders(db, save)                        # 6. loja
    store.generate_orders(db, save, rng)
    store.process_deliveries(db, save)                   # 7. transportadoras
    contracts.process_automaker_contracts(db, save)      # 8. cotas das montadoras
    if save.day % expenses.BILLING_DAYS == 0:            # 9. contas do mês e parcela do banco
        expenses.monthly_bills(db, save)
    if save.day % 7 == 0:                                # 10. novos candidatos e ofertas
        factory.generate_candidates(db, save, rng)
    if save.day % 5 == 0:
        contracts.generate_automaker_offers(db, save, rng)
    if save.cash < 0:                                    # juros do cheque especial
        ledger(db, save, "juros", save.cash * OVERDRAFT_DAILY_RATE, "Juros sobre saldo negativo")
    if save.cash < BANKRUPTCY_LIMIT:
        save.bankrupt = True
        save.paused = True
        event(db, save, "alerta", "FALÊNCIA: o saldo negativo ultrapassou o limite. Fim de jogo.")
    snapshot(db, save)                                   # 11. snapshot
    db.execute(delete(Event).where(Event.save_id == save.id, Event.day < save.day - 60))


def new_game(db: Session, company_name: str, niche: str, seed: int) -> Save:
    """Galpão vazio: o único dinheiro é o empréstimo do banco. Máquinas, equipe e insumos são por conta do jogador."""
    if niche not in C.NICHES:
        raise ValueError("nicho inválido")
    save = Save(company_name=company_name.strip()[:80] or "Minha Indústria", niche=niche, day=1,
                cash=0, reputation=0, seed=seed, paused=True, speed=1, research_v=1)
    db.add(save)
    db.flush()
    rng = rng_for(save, salt=1)
    market.init_market(db, save)
    expenses.start_loan(db, save)
    nd = C.NICHES[niche]
    factory.generate_candidates(db, save, rng, n=8)
    contracts.generate_automaker_offers(db, save, rng)
    event(db, save, "sucesso", f"Bem-vindo(a) à {save.company_name}! O galpão é seu. Hora de montar a fábrica de {nd['name']}.")
    event(db, save, "info", f"O banco liberou {fmt_money(C.LOAN_AMOUNT)}. A parcela mensal é de {fmt_money(save.loan_payment)}.")
    snapshot(db, save)
    return save
