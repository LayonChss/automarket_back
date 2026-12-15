import random

from app import catalog as C
from app.engine import formulas as F


def test_demand_responds_to_price():
    mv = 100.0
    above = F.demand_lambda(4, 50, 120, mv)
    at = F.demand_lambda(4, 50, 100, mv)
    below = F.demand_lambda(4, 50, 80, mv)
    assert above < at < below
    assert at == 4  # no valor de mercado, reputação 50 → fluxo base
    assert F.demand_label(120, mv) == "baixa"
    assert F.demand_label(100, mv) == "normal"
    assert F.demand_label(80, mv) == "alta"


def test_reputation_scales_demand():
    assert F.demand_lambda(4, 100, 100, 100) > F.demand_lambda(4, 25, 100, 100)


def test_better_machine_and_staff_improve_attributes():
    low = F.product_attributes(80, 80, 80, 55, 100, 40, 40)
    high = F.product_attributes(80, 80, 80, 92, 100, 90, 90)
    assert all(h > l for h, l in zip(high, low))
    assert all(0 <= v <= 100 for v in high)


def test_worn_machine_is_worse():
    new = F.product_attributes(80, 80, 80, 74, 100, 60, 60)
    worn = F.product_attributes(80, 80, 80, 74, 30, 60, 60)
    assert all(w < n for w, n in zip(worn, new))
    assert F.defect_rate(60, 30) > F.defect_rate(60, 100)


def test_quality_control_reduces_defects_and_efficiency_speeds_up():
    assert F.defect_rate(90, 100) < F.defect_rate(30, 100)
    assert F.daily_capacity(12, 100, 90, 1) > F.daily_capacity(12, 100, 20, 1)
    assert F.daily_capacity(12, 100, 50, 0.5) < F.daily_capacity(12, 100, 50, 1)


def test_catalog_has_two_models_per_category_and_valid_assemblies():
    for niche in C.NICHES.values():
        for part in niche["parts"]:
            for cat in C.CATEGORIES:
                assert f"{part}:{cat}:0" in C.PRODUCT_MODELS
                assert f"{part}:{cat}:1" in C.PRODUCT_MODELS
            p = C.PARTS[part]
            for comp in p.components:
                assert comp in niche["parts"]
    for m in C.PRODUCT_MODELS.values():
        assert m.base_value > 0
        assert m.machine in C.MACHINE_TYPES
        # categorias superiores valem mais
    assert C.PRODUCT_MODELS["pistao:esportivo:0"].base_value > C.PRODUCT_MODELS["pistao:basico:0"].base_value
    # conjunto montado vale mais que a soma das peças
    motor = C.PRODUCT_MODELS["motor:basico:0"]
    parts_sum = sum(C.PRODUCT_MODELS[f"{p}:basico:0"].base_value * q for p, q in motor.components.items())
    assert motor.base_value > parts_sum


def test_each_material_has_two_sellers_and_a_leader():
    for mat in C.MATERIALS:
        assert len(C.material_sellers(mat)) >= 2
        assert C.material_leader(mat) in C.material_sellers(mat)


def test_poisson_mean():
    rng = random.Random(1)
    vals = [F.poisson(rng, 3.0) for _ in range(5000)]
    assert 2.8 < sum(vals) / len(vals) < 3.2


def test_models_of_same_category_differ():
    """Modelos diferentes pedem quantidades diferentes de material (ou de peças, nos conjuntos)."""
    for part in C.PARTS.values():
        for cat in C.CATEGORIES:
            a, b = C.PRODUCT_MODELS[f"{part.key}:{cat}:0"], C.PRODUCT_MODELS[f"{part.key}:{cat}:1"]
            assert (a.materials, a.components) != (b.materials, b.components), (part.key, cat)
    assert C.PRODUCT_MODELS["motor:basico:1"].components["pistao"] > C.PRODUCT_MODELS["motor:basico:0"].components["pistao"]


def test_cheaper_supplier_delivers_slower():
    for mat in C.MATERIALS:
        leader = C.material_leader(mat)
        for sid in C.material_sellers(mat):
            if sid != leader:
                assert C.SUPPLIERS[sid]["materials"][mat] >= 1.10
                assert C.lead_days(sid, mat) < C.lead_days(leader, mat)
