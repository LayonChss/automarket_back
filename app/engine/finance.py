"""Relatórios financeiros a partir do razão (ledger)."""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import CashSnapshot, Ledger, Machine, Save
from .tick import inventory_value

CATEGORY_LABELS = {
    "venda_loja": "Vendas na loja online",
    "venda_contrato": "Vendas por contrato (montadoras)",
    "venda_ativos": "Venda de máquinas",
    "materia_prima": "Matéria-prima",
    "salarios": "Salários e rescisões",
    "treinamento": "Treinamentos",
    "manutencao": "Manutenção e reparos",
    "maquinas": "Compra de máquinas (investimento)",
    "pesquisa": "Pesquisa e desenvolvimento (investimento)",
    "frete": "Fretes",
    "impostos": "Impostos sobre vendas",
    "penalidades": "Multas contratuais",
    "custos_fixos": "Custos fixos",
    "energia": "Energia elétrica",
    "licencas": "Licenças e impostos do galpão",
    "seguro": "Seguro",
    "administrativo": "Contabilidade e administração",
    "loja_online": "Plataforma da loja online",
    "juros": "Juros do cheque especial",
    "juros_emprestimo": "Juros do empréstimo",
    "emprestimo": "Empréstimo recebido",
    "amortizacao": "Amortização do empréstimo",
}
REVENUE = {"venda_loja", "venda_contrato"}
OPERATING_COSTS = {"impostos", "materia_prima", "salarios", "treinamento", "manutencao", "frete", "custos_fixos", "energia",
                   "licencas", "seguro", "administrativo", "loja_online"}
OTHER = {"penalidades", "juros", "juros_emprestimo"}
FINANCING = {"emprestimo", "amortizacao"}
INVEST = {"maquinas", "pesquisa", "venda_ativos"}


def report(db: Session, save: Save, period: int | None) -> dict:
    start = max(1, save.day - period + 1) if period else 1
    rows = db.execute(select(Ledger.category, func.sum(Ledger.amount)).where(
        Ledger.save_id == save.id, Ledger.day >= start).group_by(Ledger.category)).all()
    by_cat = {c: round(v, 2) for c, v in rows}
    revenue = sum(v for c, v in by_cat.items() if c in REVENUE)
    op_costs = sum(v for c, v in by_cat.items() if c in OPERATING_COSTS)
    other = sum(v for c, v in by_cat.items() if c in OTHER)
    invest = sum(v for c, v in by_cat.items() if c in INVEST)
    financing = sum(v for c, v in by_cat.items() if c in FINANCING)
    operating = revenue + op_costs
    net = operating + other

    # séries diárias
    daily = defaultdict(lambda: {"receitas": 0.0, "despesas": 0.0})
    for day, cat, amt in db.execute(select(Ledger.day, Ledger.category, func.sum(Ledger.amount)).where(
            Ledger.save_id == save.id, Ledger.day >= start).group_by(Ledger.day, Ledger.category)):
        if cat in REVENUE:
            daily[day]["receitas"] += amt
        elif cat not in INVEST and cat not in FINANCING:
            daily[day]["despesas"] += -amt
    snaps = list(db.scalars(select(CashSnapshot).where(CashSnapshot.save_id == save.id, CashSnapshot.day >= start)
                            .order_by(CashSnapshot.day)))
    series = [{"day": s.day, "cash": round(s.cash, 2), "reputation": s.reputation,
               "inventory": s.inventory_value,
               "receitas": round(daily[s.day]["receitas"], 2), "despesas": round(daily[s.day]["despesas"], 2)}
              for s in snaps]

    machines_value = db.scalar(select(func.coalesce(func.sum(Machine.purchase_price * Machine.condition / 200), 0))
                               .where(Machine.save_id == save.id)) or 0
    inv = inventory_value(db, save)
    recent = list(db.scalars(select(Ledger).where(Ledger.save_id == save.id).order_by(Ledger.id.desc()).limit(40)))
    def group(c: str) -> str:
        return ("receita" if c in REVENUE else "operacional" if c in OPERATING_COSTS else "outros" if c in OTHER
                else "investimento" if c in INVEST else "financiamento")
    lines = [{"category": c, "label": CATEGORY_LABELS.get(c, c), "amount": v, "group": group(c)} for c, v in
             sorted(by_cat.items(), key=lambda kv: -kv[1])]
    return {
        "period_start": start, "period_end": save.day,
        "revenue": round(revenue, 2), "operating_costs": round(op_costs, 2), "operating_result": round(operating, 2),
        "other": round(other, 2), "net_result": round(net, 2), "investments": round(invest, 2), "financing": round(financing, 2),
        "loan_balance": round(save.loan_balance, 2),
        "margin": round(net / revenue * 100, 1) if revenue else None,
        "lines": lines,
        "balance": {"cash": round(save.cash, 2), "inventory": inv, "machines": round(float(machines_value), 2),
                    "debt": round(save.loan_balance, 2),
                    "equity": round(save.cash + inv + float(machines_value) - save.loan_balance, 2)},
        "series": series,
        "recent": [{"id": r.id, "day": r.day, "category": r.category, "label": CATEGORY_LABELS.get(r.category, r.category),
                    "amount": r.amount, "description": r.description} for r in recent],
    }
