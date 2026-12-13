"""Fórmulas puras do jogo (sem banco). Ajuste o balanceamento aqui."""
from __future__ import annotations

import math


def clamp(v: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, v))


# ---------------------------------------------------------------- produção
def effective_precision(precision: float, condition: float) -> float:
    """Máquina gasta perde parte da precisão."""
    return precision * (0.7 + 0.3 * condition / 100)


def _skill_factor(blend: float) -> float:
    """Converte um índice de habilidade 0..100 num fator 0.4..1.0 sobre o atributo base do modelo."""
    return 0.4 + 0.6 * clamp(blend) / 100


def product_attributes(
    base_q: float, base_d: float, base_p: float,
    machine_precision: float, machine_condition: float,
    technical: float, quality_control: float,
) -> tuple[float, float, float]:
    """Qualidade, durabilidade e desempenho (%) de uma peça produzida."""
    pe = effective_precision(machine_precision, machine_condition)
    q = base_q * _skill_factor(0.55 * pe + 0.45 * technical)
    d = base_d * _skill_factor(0.5 * quality_control + 0.5 * pe)
    p = base_p * _skill_factor(0.7 * pe + 0.3 * technical)
    return round(clamp(q), 1), round(clamp(d), 1), round(clamp(p), 1)


def assembly_attributes(
    component_attrs: tuple[float, float, float], skill_attrs: tuple[float, float, float]
) -> tuple[float, float, float]:
    """Conjunto montado: 80% vem dos componentes, 20% da montagem."""
    return tuple(round(clamp(0.8 * c + 0.2 * s), 1) for c, s in zip(component_attrs, skill_attrs))  # type: ignore


def defect_rate(quality_control: float, machine_condition: float) -> float:
    return clamp(0.15 * (1 - quality_control / 100) * (1 + (100 - machine_condition) / 100), 0, 1)


def daily_capacity(volume: float, condition: float, efficiency: float, staff_ratio: float) -> float:
    """Unidades de trabalho processadas por dia por uma máquina."""
    return volume * (0.5 + 0.5 * condition / 100) * (1 + efficiency / 200) * clamp(staff_ratio, 0, 1)


def breakdown_chance(condition: float) -> float:
    return 0.0 if condition >= 40 else (40 - condition) / 100 * 0.5


def maintenance_cost(purchase_price: float, condition: float) -> float:
    return round(purchase_price * 0.0008 * (100 - condition) + 300, 2)


def repair_cost(purchase_price: float) -> float:
    return round(purchase_price * 0.10, 2)


def resale_value(purchase_price: float, condition: float) -> float:
    return round(purchase_price * 0.5 * condition / 100, 2)


# ---------------------------------------------------------------- mercado
def score(q: float, d: float, p: float) -> float:
    return (q + d + p) / 300


def market_value(model_value: float, q: float, d: float, p: float) -> float:
    """Valor de mercado de uma unidade com os atributos dados."""
    return round(model_value * (0.6 + 0.4 * score(q, d, p)), 2)


def demand_lambda(base_demand: float, reputation: float, price: float, market_val: float) -> float:
    """Unidades/dia esperadas. Acima do mercado → menos pedidos; abaixo → muitos."""
    if market_val <= 0 or price <= 0:
        return 0.0
    ratio = price / market_val
    elasticity = math.exp(clamp(-4 * (ratio - 1), -4, 1.5))
    rep = 0.35 + 0.65 * math.sqrt(clamp(reputation) / 50)  # empresa desconhecida ainda vende um pouco
    return base_demand * rep * elasticity


def demand_label(price: float, market_val: float) -> str:
    if market_val <= 0:
        return "normal"
    r = price / market_val
    if r > 1.05:
        return "baixa"
    if r < 0.95:
        return "alta"
    return "normal"


def freight_cost(carrier: dict, order_value: float) -> float:
    return round(carrier["fixed"] + carrier["pct"] * order_value, 2)


# ---------------------------------------------------------------- pessoal
def candidate_salary(technical: float, efficiency: float, quality_control: float) -> float:
    avg = (technical + efficiency + quality_control) / 3
    return round(1200 + 24 * avg, -1)


def training_cost(skill_value: float) -> float:
    return round(1500 + 30 * skill_value, -1)


def training_gain(skill_value: float, roll: float) -> float:
    """roll em [5, 15]; retorno decrescente perto de 100."""
    return round(max(1.0, roll * (1 - skill_value / 110)), 1)


# ---------------------------------------------------------------- contratos
def supplier_discount(volume_tier: int, months: int) -> float:
    base = {0: 0.08, 1: 0.13, 2: 0.18}[volume_tier]
    return base + (0.02 if months >= 6 else 0.0)


def poisson(rng, lam: float) -> int:
    if lam <= 0:
        return 0
    if lam > 30:  # aproximação normal
        return max(0, int(round(rng.gauss(lam, math.sqrt(lam)))))
    L, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= L:
            return k
        k += 1


def binomial(rng, n: int, p: float) -> int:
    if n <= 0 or p <= 0:
        return 0
    if n > 60:
        mean, sd = n * p, math.sqrt(n * p * (1 - p))
        return int(clamp(round(rng.gauss(mean, sd)), 0, n))
    return sum(1 for _ in range(n) if rng.random() < p)
