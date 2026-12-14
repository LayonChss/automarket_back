"""Despesas recorrentes da fábrica (energia, licenças, seguro, administrativo, folha) e o empréstimo bancário."""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import catalog as C
from ..models import Employee, Ledger, Machine, Save
from .common import GameError, event, fmt_money, ledger, require_cash

BILLING_DAYS = 30

EXPENSE_LABELS = {
    "salarios": "Salários",
    "energia": "Energia elétrica",
    "licencas": "Licenças e impostos do galpão",
    "seguro": "Seguro das máquinas",
    "administrativo": "Contabilidade e administração",
    "loja_online": "Plataforma da loja online",
    "juros_emprestimo": "Juros do empréstimo",
    "amortizacao": "Amortização do empréstimo",
}


# ---------------------------------------------------------------- energia
def machine_kw(m: Machine) -> float:
    return C.MACHINE_TYPES[m.mtype]["kw"] * C.MACHINE_TIERS[m.tier]["kw_mult"]


def daily_kwh(machines: list[Machine], running_ids: set[int]) -> float:
    kwh = C.ENERGY_FACILITY_KWH
    for m in machines:
        kw = machine_kw(m)
        kwh += kw * C.ENERGY_HOURS_RUNNING if m.id in running_ids else kw * C.ENERGY_STANDBY * 24
    return kwh


def accrue_energy(db: Session, save: Save, running_ids: set[int], frac: float = 1.0) -> None:
    machines = list(db.scalars(select(Machine).where(Machine.save_id == save.id)))
    save.energy_kwh = round((save.energy_kwh or 0) + daily_kwh(machines, running_ids) * frac, 3)


# ---------------------------------------------------------------- contas do mês
def _fixed_items(db: Session, save: Save) -> list[tuple[str, str, float]]:
    """(categoria, descrição, valor) das despesas fixas do mês, exceto energia e empréstimo."""
    emps = list(db.scalars(select(Employee).where(Employee.save_id == save.id)))
    machine_value = db.scalar(select(func.coalesce(func.sum(Machine.purchase_price), 0))
                              .where(Machine.save_id == save.id)) or 0
    items = [("salarios", f"Folha de pagamento ({len(emps)} funcionários)", sum(e.salary for e in emps))]
    for cat, (desc, value) in C.MONTHLY_FIXED.items():
        items.append((cat, desc, value))
    items.append(("seguro", "Seguro patrimonial e das máquinas",
                  C.INSURANCE_BASE + C.INSURANCE_RATE * float(machine_value)))
    items.append(("administrativo", "Contabilidade, RH e escritório",
                  C.ADMIN_BASE + C.ADMIN_PER_EMPLOYEE * len(emps)))
    return [(c, d, round(v, 2)) for c, d, v in items if v > 0]


def loan_split(save: Save) -> tuple[float, float]:
    """(juros, amortização) da próxima parcela."""
    if save.loan_balance <= 0.005 or save.loan_months_left <= 0:
        return 0.0, 0.0
    interest = round(save.loan_balance * save.loan_rate, 2)
    principal = save.loan_balance if save.loan_months_left == 1 else min(save.loan_balance, save.loan_payment - interest)
    return interest, round(principal, 2)


def monthly_bills(db: Session, save: Save) -> None:
    total = 0.0
    for cat, desc, value in _fixed_items(db, save):
        ledger(db, save, cat, -value, desc)
        total += value
    energy = round(save.energy_kwh * C.ENERGY_TARIFF, 2)
    if energy > 0:
        ledger(db, save, "energia", -energy, f"Conta de energia ({save.energy_kwh:,.0f} kWh)".replace(",", "."))
        total += energy
    save.energy_kwh = 0
    interest, principal = loan_split(save)
    if interest or principal:
        n = C.LOAN_MONTHS - save.loan_months_left + 1
        ledger(db, save, "juros_emprestimo", -interest, f"Juros da parcela {n}/{C.LOAN_MONTHS} do empréstimo")
        ledger(db, save, "amortizacao", -principal, f"Amortização da parcela {n}/{C.LOAN_MONTHS} do empréstimo")
        save.loan_balance = round(max(0.0, save.loan_balance - principal), 2)
        save.loan_months_left -= 1
        total += interest + principal
        if save.loan_balance <= 0.005:
            save.loan_balance, save.loan_months_left = 0, 0
            event(db, save, "sucesso", "Última parcela paga: o empréstimo está quitado!")
    event(db, save, "info", f"Contas do mês pagas: {fmt_money(total)}. Detalhes em Finanças › Despesas.")


# ---------------------------------------------------------------- empréstimo
def price_payment(principal: float, rate: float, months: int) -> float:
    return round(principal * rate / (1 - (1 + rate) ** -months), 2)


def start_loan(db: Session, save: Save) -> None:
    save.loan_principal = C.LOAN_AMOUNT
    save.loan_balance = C.LOAN_AMOUNT
    save.loan_rate = C.LOAN_RATE
    save.loan_months_left = C.LOAN_MONTHS
    save.loan_payment = price_payment(C.LOAN_AMOUNT, C.LOAN_RATE, C.LOAN_MONTHS)
    ledger(db, save, "emprestimo", C.LOAN_AMOUNT, "Empréstimo do Banco Porto Ferraz")


def payoff_loan(db: Session, save: Save) -> dict:
    if save.loan_balance <= 0.005:
        raise GameError("Você não tem empréstimo em aberto.")
    value = round(save.loan_balance, 2)
    require_cash(save, value)
    ledger(db, save, "amortizacao", -value, "Quitação antecipada do empréstimo")
    saved = round(save.loan_payment * save.loan_months_left - value, 2)
    save.loan_balance, save.loan_months_left = 0, 0
    event(db, save, "sucesso", f"Empréstimo quitado! Você economizou {fmt_money(saved)} em juros futuros.")
    return {"message": f"Empréstimo quitado por {fmt_money(value)}. Juros evitados: {fmt_money(saved)}."}


def loan_info(save: Save) -> dict:
    interest, principal = loan_split(save)
    remaining_payments = round(save.loan_payment * save.loan_months_left, 2)
    return {
        "principal": save.loan_principal, "balance": round(save.loan_balance, 2),
        "rate": save.loan_rate, "payment": save.loan_payment, "months_left": save.loan_months_left,
        "months_total": C.LOAN_MONTHS if save.loan_principal else 0,
        "next_interest": interest, "next_principal": principal,
        "interest_saved_if_payoff": round(max(0.0, remaining_payments - save.loan_balance), 2),
        "active": save.loan_balance > 0.005,
    }


# ---------------------------------------------------------------- tela de despesas
def overview(db: Session, save: Save) -> dict:
    days_into = save.day % BILLING_DAYS
    next_bill_day = save.day + (BILLING_DAYS - days_into)
    elapsed = max(1, days_into)
    machines = list(db.scalars(select(Machine).where(Machine.save_id == save.id)))
    kwh_full = save.energy_kwh / elapsed * BILLING_DAYS if days_into else daily_kwh(machines, set()) * BILLING_DAYS
    upcoming = [{"category": c, "label": EXPENSE_LABELS[c], "description": d, "amount": v}
                for c, d, v in _fixed_items(db, save)]
    upcoming.append({"category": "energia", "label": EXPENSE_LABELS["energia"],
                     "description": f"{save.energy_kwh:,.0f} kWh até agora · estimativa do mês".replace(",", "."),
                     "amount": round(kwh_full * C.ENERGY_TARIFF, 2), "estimate": True})
    interest, principal = loan_split(save)
    if interest or principal:
        upcoming.append({"category": "emprestimo", "label": "Parcela do empréstimo",
                         "description": f"Juros {fmt_money(interest)} + amortização {fmt_money(principal)}",
                         "amount": round(interest + principal, 2)})
    upcoming.sort(key=lambda x: -x["amount"])

    # histórico por mês (despesas, tudo que saiu do caixa exceto compra de máquinas)
    months: dict[int, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for day, cat, amt in db.execute(select(Ledger.day, Ledger.category, func.sum(Ledger.amount)).where(
            Ledger.save_id == save.id, Ledger.amount < 0, Ledger.category.not_in(["maquinas", "pesquisa"]))
            .group_by(Ledger.day, Ledger.category)):
        months[(day - 1) // BILLING_DAYS + 1][cat] += -amt
    from .finance import CATEGORY_LABELS
    history = [{"month": m, "total": round(sum(v.values()), 2),
                "items": sorted(({"category": c, "label": CATEGORY_LABELS.get(c, c), "amount": round(a, 2)}
                                 for c, a in v.items()), key=lambda x: -x["amount"])}
               for m, v in sorted(months.items(), reverse=True)[:6]]
    return {
        "day": save.day, "next_bill_day": next_bill_day, "days_to_bill": next_bill_day - save.day,
        "upcoming": upcoming, "upcoming_total": round(sum(x["amount"] for x in upcoming), 2),
        "energy": {"kwh_month": round(save.energy_kwh, 1), "tariff": C.ENERGY_TARIFF,
                   "machines": [{"id": m.id, "name": C.MACHINE_TYPES[m.mtype]["name"], "kw": machine_kw(m)}
                                for m in machines]},
        "loan": loan_info(save),
        "history": history,
    }
