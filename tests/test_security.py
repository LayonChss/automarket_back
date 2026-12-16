"""Proteções HTTP: CSRF, NaN/Infinity, limites de entrada, documentação e cabeçalhos."""
import pytest

EVIL = {"Origin": "https://site-malicioso.example"}
FRONT = {"Origin": "http://localhost:5173"}


@pytest.fixture
def game(client):
    r = client.post("/api/saves", json={"company_name": "Seg", "niche": "motores"})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_csrf_blocks_foreign_origin(client, game):
    assert client.post("/api/machines", json={"mtype": "usinagem", "tier": 1}).status_code == 200
    mid = client.get("/api/machines").json()["machines"][0]["id"]
    # POST sem corpo vindo de outro site: recusado e a máquina continua lá
    r = client.post(f"/api/machines/{mid}/sell", headers=EVIL)
    assert r.status_code == 403
    assert len(client.get("/api/machines").json()["machines"]) == 1
    assert client.post(f"/api/saves/{game}/load", headers=EVIL).status_code == 403
    assert client.delete(f"/api/saves/{game}", headers=EVIL).status_code == 403
    assert client.post("/api/saves/close", headers={"Origin": "null"}).status_code == 403
    assert client.post("/api/saves/close", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    # o próprio front (via proxy do Vite) continua funcionando
    assert client.post(f"/api/saves/{game}/load", headers=FRONT).status_code == 200
    # leitura não é afetada
    assert client.get("/api/state", headers=EVIL).status_code == 200


def test_csrf_configured_origins(client, game, monkeypatch):
    monkeypatch.setenv("AUTOMARKET_ORIGINS", "https://automarket.example")
    assert client.post(f"/api/saves/{game}/load", headers={"Origin": "https://automarket.example"}).status_code == 200
    assert client.post(f"/api/saves/{game}/load", headers=FRONT).status_code == 403


def test_cors_only_for_allowed_origins(client):
    r = client.options("/api/saves/close", headers={**EVIL, "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in r.headers
    r = client.options("/api/saves/close", headers={**FRONT, "Access-Control-Request-Method": "POST"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"


@pytest.mark.parametrize("value", ["Infinity", "-Infinity", "NaN"])
def test_non_finite_numbers_rejected(client, game, value):
    model = client.get("/api/models").json()[0]["key"]
    r = client.put(f"/api/store/listings/{model}", content='{"price": %s}' % value,
                   headers={"content-type": "application/json"})
    assert r.status_code == 422
    r = client.post("/api/market/buy", content='{"supplier":"sidernova","material":"aluminio","qty":%s}' % value,
                    headers={"content-type": "application/json"})
    assert r.status_code == 422
    assert client.get("/api/store").status_code == 200


def test_listing_price_has_ceiling(client, game):
    model = client.get("/api/models").json()[0]["key"]
    assert client.put(f"/api/store/listings/{model}", json={"price": 1e308}).status_code == 422


def test_tiny_purchase_rejected(client, game):
    r = client.post("/api/market/buy", json={"supplier": "sidernova", "material": "aluminio", "qty": 0.0001})
    assert r.status_code == 400 and "mínima" in r.json()["detail"]
    assert client.get("/api/state").json()["cash"] == 90_000
    assert client.post("/api/market/buy", json={"supplier": "sidernova", "material": "aluminio", "qty": 1}).status_code == 200


@pytest.mark.parametrize("url", ["/api/saves/0/load", f"/api/saves/{2**70}/load", "/api/machines/-1/sell",
                                 f"/api/staff/{2**40}/fire"])
def test_ids_out_of_range(client, game, url):
    assert client.post(url).status_code == 422


def test_body_ids_out_of_range(client, game):
    r = client.post("/api/production", json={"model": "x", "machine_id": 2**70, "qty": 1})
    assert r.status_code == 422


def test_docs_disabled_by_default(client):
    for url in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(url).status_code == 404


def test_body_size_limit(client):
    big = '{"company_name":"x","niche":"motores","x":"' + "A" * 200_000 + '"}'
    r = client.post("/api/saves", content=big, headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_security_headers(client):
    h = client.get("/api/health").headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"
    assert "default-src 'none'" in h["content-security-policy"]
    assert h["cache-control"] == "no-store"


def test_validation_error_does_not_echo_input(client, game):
    r = client.post("/api/market/buy", json={"supplier": "sidernova", "material": "aluminio", "qty": "segredo"})
    assert r.status_code == 422 and "segredo" not in r.text
