"""Testes de ponta a ponta via API + ticks manuais."""
from app.engine.tick import run_tick
from app.models import AutomakerContract, AutomakerOffer, Save


def tick(db, save_id, n=1):
    for _ in range(n):
        s = db.get(Save, save_id)
        run_tick(db, s)
        db.commit()


def test_full_loop(client, db):
    r = client.post("/api/saves", json={"company_name": "Teste Motores", "niche": "motores"})
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    st = client.get("/api/state").json()
    assert st["day"] == 1 and st["niche"] == "motores"
    # galpão vazio: só o dinheiro do empréstimo
    assert st["cash"] == 90_000 and st["loan_balance"] == 90_000 and st["reputation"] == 0
    assert client.get("/api/machines").json()["machines"] == []
    tut = client.get("/api/tutorial").json()
    assert tut["part"] == "pistao" and not any(tut["checks"].values())

    # pesquisa: sem ela nada pode ser produzido
    assert all(m["locked"] for m in client.get("/api/models").json())
    assert client.post("/api/research/cat:executivo").status_code == 400  # exige o Básico antes
    assert client.post("/api/research/part:motor").status_code == 400     # exige todas as peças antes
    for key in ("cat:basico", "part:pistao"):
        r = client.post(f"/api/research/{key}")
        assert r.status_code == 200, r.text
    assert client.post("/api/research/part:pistao").status_code == 400    # já em andamento
    assert client.get("/api/tutorial").json()["checks"]["research"]
    assert client.get("/api/state").json()["cash"] == 90_000 - 12_000 - 11_500

    # contrata 2 operadores e compra a máquina: eles vão direto para ela
    cands = client.get("/api/staff").json()["candidates"]
    for c in cands[:2]:
        assert client.post(f"/api/staff/hire/{c['id']}").status_code == 200
    assert client.post("/api/machines", json={"mtype": "usinagem", "tier": 1}).status_code == 200
    tut = client.get("/api/tutorial").json()["checks"]
    assert tut["hired"] and tut["machine"] and tut["staffed"] and not tut["production"]

    # mercado
    mk = client.get("/api/market/materials").json()
    assert len(mk["offers"]) == 16
    cash0 = client.get("/api/state").json()["cash"]
    r = client.post("/api/market/buy", json={"supplier": "sidernova", "material": "aluminio", "qty": 100})
    assert r.status_code == 200, r.text
    assert client.get("/api/state").json()["cash"] < cash0
    # a compra vem de caminhão: a fornecedora rápida (não líder) entrega no dia seguinte
    assert client.get("/api/market/materials").json()["deliveries"][0]["days_left"] == 1
    assert client.get("/api/tutorial").json()["checks"]["materials"]
    assert not client.get("/api/tutorial").json()["checks"]["arrived"]
    tick(db, sid, 1)
    assert client.get("/api/market/materials").json()["deliveries"] == []
    locked = client.post("/api/production/preview", json={"model": "pistao:basico:0", "qty": 1}).json()
    assert not locked["ok"]  # a pesquisa ainda não terminou
    tick(db, sid, 1)
    assert client.get("/api/tutorial").json()["checks"]["research_done"]
    models = {m["key"]: m for m in client.get("/api/models").json()}
    assert models["pistao:basico:0"]["locked"] is None and models["pistao:executivo:0"]["locked"]
    assert client.get("/api/tutorial").json()["checks"]["arrived"]

    # produção de pistões na usinagem
    machines = client.get("/api/machines").json()["machines"]
    usinagem = next(m for m in machines if m["mtype"] == "usinagem")
    assert usinagem["staff_count"] == 2
    pv = client.post("/api/production/preview", json={"model": "pistao:basico:0", "machine_id": usinagem["id"], "qty": 30}).json()
    assert pv["ok"] and pv["expected"]["units_per_day"] > 0
    # esportivo exige máquina nível 3
    bad = client.post("/api/production", json={"model": "pistao:esportivo:0", "machine_id": usinagem["id"], "qty": 5})
    assert bad.status_code == 400
    r = client.post("/api/production", json={"model": "pistao:basico:0", "machine_id": usinagem["id"], "qty": 30})
    assert r.status_code == 200, r.text
    tick(db, sid, 5)
    prod = client.get("/api/production").json()
    assert prod[0]["status"] == "concluida"
    assert client.get("/api/tutorial").json()["checks"]["produced"]
    parts = client.get("/api/inventory/parts").json()["items"]
    assert parts and parts[0]["qty"] > 0 and 0 < parts[0]["quality"] <= 100

    # loja: preço muito abaixo do mercado gera pedidos
    store = client.get("/api/store").json()
    item = next(p for p in store["products"] if p["model"] == "pistao:basico:0")
    client.put("/api/store/listings/pistao:basico:0", json={"price": round(item["market_value"] * 0.7, 2), "active": True})
    tick(db, sid, 3)
    orders = [o for o in client.get("/api/store").json()["orders"] if o["status"] == "pendente"]
    assert orders, "esperava pedidos com preço abaixo do mercado"
    o = next((x for x in orders if x["in_stock"]), None)
    assert o is not None
    r = client.post(f"/api/store/orders/{o['id']}/ship", json={"carrier": "expressa"})
    assert r.status_code == 200, r.text
    tick(db, sid, 3)
    sent = next(x for x in client.get("/api/store").json()["orders"] if x["id"] == o["id"])
    assert sent["status"] == "entregue" and sent["paid"]
    assert sent["tax"] == round(sent["total"] * 0.12, 2)
    assert sent["cost"] > 0 and abs(sent["profit"] - (sent["total"] - sent["cost"] - sent["freight"] - sent["tax"])) < 0.02
    rep_lines = {l["category"] for l in client.get("/api/finance/report?period=0").json()["lines"]}
    assert "impostos" in rep_lines
    # com pistão básico pesquisado e a usinagem comprada, as montadoras oferecem algo que dá para produzir
    from app.engine import contracts as K
    from app.engine.common import rng_for
    s = db.get(Save, sid)
    db.query(AutomakerOffer).filter_by(save_id=sid).delete()
    K.generate_automaker_offers(db, s, rng_for(s, salt=7))
    db.commit()
    doable = db.query(AutomakerOffer).filter_by(save_id=sid, part="pistao", category="basico").all()
    assert len(doable) >= 2 and all(o.min_quality <= 52 for o in doable)
    assert all(client.get("/api/tutorial").json()["checks"].values())

    # contratos só com 50 de reputação
    r = client.post("/api/contracts/suppliers", json={"supplier": "sidernova", "material": "aco", "volume_tier": 0, "months": 3})
    assert r.status_code == 400 and client.get("/api/contracts/suppliers").json()["locked"]
    s = db.get(Save, sid)
    s.reputation = 50
    db.commit()

    # contrato de fornecedor
    r = client.post("/api/contracts/suppliers", json={"supplier": "sidernova", "material": "aco", "volume_tier": 0, "months": 3})
    assert r.status_code == 200, r.text
    active = client.get("/api/contracts/suppliers").json()["active"]
    assert active[0]["deliveries_done"] == 1

    # contrato com montadora vencido gera penalidade
    offer = db.query(AutomakerOffer).filter_by(save_id=sid).first()
    assert offer is not None
    r = client.post(f"/api/contracts/automakers/offers/{offer.id}/sign")
    assert r.status_code == 200, r.text
    c = db.query(AutomakerContract).filter_by(save_id=sid).first()
    rep_before = db.get(Save, sid).reputation
    db.expire_all()
    tick(db, sid, 31)
    pens = client.get("/api/contracts/penalties").json()
    assert any(p["contract_id"] == c.id for p in pens["items"])
    assert db.get(Save, sid).reputation < rep_before + 5

    # finanças refletem tudo
    rep = client.get("/api/finance/report?period=0").json()
    cats = {l["category"] for l in rep["lines"]}
    assert {"venda_loja", "materia_prima", "frete", "penalidades", "salarios", "energia", "licencas",
            "seguro", "administrativo", "juros_emprestimo", "amortizacao", "emprestimo"} <= cats
    # a entrada do empréstimo e a amortização não contam como receita/despesa do resultado
    assert next(l for l in rep["lines"] if l["category"] == "emprestimo")["group"] == "financiamento"

    # despesas e quitação do empréstimo
    ex = client.get("/api/finance/expenses").json()
    assert ex["loan"]["months_left"] == 35 and ex["loan"]["balance"] < 90_000
    assert {u["category"] for u in ex["upcoming"]} >= {"salarios", "energia", "emprestimo"}
    s = db.get(Save, sid)
    s.cash = 500_000
    db.commit()
    r = client.post("/api/finance/loan/payoff")
    assert r.status_code == 200, r.text
    assert client.get("/api/state").json()["loan_balance"] == 0
    assert client.post("/api/finance/loan/payoff").status_code == 400
    assert len(rep["series"]) > 30

    hist = client.get("/api/contracts/history").json()["items"]
    assert len(hist) >= 2


def test_assembly_consumes_components(client, db):
    r = client.post("/api/saves", json={"company_name": "Teste Estrutura", "niche": "estrutura"})
    sid = r.json()["id"]
    from app.engine import factory
    from app.models import Employee, PartLot  # noqa: F401
    s = db.get(Save, sid)
    # dá 1 linha de montagem e peças prontas
    s.cash = 1_000_000
    m = factory.buy_machine(db, s, "montagem", 1)
    s.research_v = 0  # save "antigo": tudo pesquisado
    for part, qty in (("chassi", 3), ("lataria", 3), ("suspensao", 5)):
        db.add(PartLot(save_id=sid, model=f"{part}:basico:0", qty=qty, quality=60, durability=60, performance=60,
                       unit_cost=500, day_created=1, produced_total=qty))
    db.commit()
    cand = client.get("/api/staff").json()["candidates"][0]
    client.post(f"/api/staff/hire/{cand['id']}")
    assert db.query(Employee).filter_by(save_id=sid).first().machine_id == m.id
    r = client.post("/api/production", json={"model": "conjunto_estrutural:basico:0", "machine_id": m.id, "qty": 2})
    assert r.status_code == 200, r.text
    left = {l["part"]: l["qty"] for l in client.get("/api/inventory/parts").json()["items"]}
    assert left == {"chassi": 1, "lataria": 1, "suspensao": 1}
    tick(db, sid, 3)
    items = client.get("/api/inventory/parts").json()["items"]
    assert any(i["part"] == "conjunto_estrutural" for i in items)


def test_continuous_production(client, db):
    """A produção anda em frações de dia e termina sem esperar a virada."""
    from app.engine.tick import run_partial
    client.post("/api/saves", json={"company_name": "Contínua", "niche": "motores"})
    sid = client.get("/api/state").json()["id"]
    for c in client.get("/api/staff").json()["candidates"][:2]:
        client.post(f"/api/staff/hire/{c['id']}")
    mid = client.post("/api/machines", json={"mtype": "usinagem", "tier": 1}).json()["id"]
    client.post("/api/market/buy", json={"supplier": "sidernova", "material": "aluminio", "qty": 40})
    s = db.get(Save, sid)
    s.research_v = 0
    tick(db, sid, 1)
    assert client.post("/api/production", json={"model": "pistao:basico:0", "machine_id": mid, "qty": 4}).status_code == 200
    day = db.get(Save, sid).day
    progress = []
    for _ in range(10):
        s = db.get(Save, sid)
        run_partial(db, s, 0.1)
        db.commit()
        progress.append(client.get("/api/production").json()[0]["progress"])
    assert progress == sorted(progress) and progress[0] > 0
    assert client.get("/api/production").json()[0]["status"] == "concluida"
    assert db.get(Save, sid).day == day  # terminou no mesmo dia
