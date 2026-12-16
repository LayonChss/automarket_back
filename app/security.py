"""Proteções HTTP da API: origens permitidas (CORS + CSRF), limite de corpo, cabeçalhos de segurança,
números sem NaN/Infinity e IDs com faixa válida.

Configuração por variáveis de ambiente:
  AUTOMARKET_ORIGINS  origens do front permitidas, separadas por vírgula (ex.: https://automarket.com.br).
                      Sem ela, só valem http://localhost e http://127.0.0.1 em qualquer porta (desenvolvimento).
  AUTOMARKET_DOCS=1   liga /docs, /redoc e /openapi.json (desligados por padrão).
"""
from __future__ import annotations

import json
import math
import os
import re
from typing import Annotated

from fastapi import FastAPI, Path, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

MAX_ID = 2**31 - 1
MAX_BODY_BYTES = 64 * 1024
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
DEV_ORIGIN_RE = r"^https?://(localhost|127\.0\.0\.1)(:\d{1,5})?$"

PathId = Annotated[int, Path(ge=1, le=MAX_ID)]
BodyId = Annotated[int, Field(ge=1, le=MAX_ID)]


class Body(BaseModel):
    """Base de todo corpo de requisição: recusa NaN e ±Infinity em qualquer número."""
    model_config = ConfigDict(allow_inf_nan=False)


def docs_enabled() -> bool:
    return os.environ.get("AUTOMARKET_DOCS") == "1"


def _configured_origins() -> list[str]:
    raw = os.environ.get("AUTOMARKET_ORIGINS", "")
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


def origin_allowed(origin: str) -> bool:
    configured = _configured_origins()
    if configured:
        return origin in configured
    return re.match(DEV_ORIGIN_RE, origin) is not None


def _json(send, status: int, detail: str):
    body = json.dumps({"detail": detail}, ensure_ascii=False).encode()

    async def respond():
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json; charset=utf-8"),
                                (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
    return respond()


class CSRFMiddleware:
    """Ações (POST/PUT/PATCH/DELETE) só valem vindas do próprio front.

    O CORS só impede outro site de *ler* a resposta; um POST sem corpo ainda seria executado.
    Navegadores sempre mandam Origin nesses métodos, então uma origem desconhecida é recusada aqui.
    Clientes fora do navegador (testes, scripts) não mandam Origin e não são alvo de CSRF.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] in UNSAFE_METHODS:
            headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
            origin = headers.get("origin")
            if origin is not None and not origin_allowed(origin):
                return await _json(send, 403, "Origem não permitida.")
            if origin is None and headers.get("sec-fetch-site") == "cross-site":
                return await _json(send, 403, "Origem não permitida.")
        await self.app(scope, receive, send)


class BodyLimitMiddleware:
    """Recusa corpos maiores que MAX_BODY_BYTES (pelo Content-Length e contando o que chega)."""

    def __init__(self, app, limit: int = MAX_BODY_BYTES):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        for k, v in scope["headers"]:
            if k.lower() == b"content-length":
                try:
                    too_big = int(v) > self.limit
                except ValueError:
                    return await _json(send, 400, "Content-Length inválido.")
                if too_big:
                    return await _json(send, 413, "Requisição grande demais.")
        received = 0
        started = False

        async def limited_receive():
            nonlocal received
            msg = await receive()
            if msg["type"] == "http.request":
                received += len(msg.get("body", b""))
                if received > self.limit:
                    raise _TooLarge()
            return msg

        async def tracking_send(msg):
            nonlocal started
            if msg["type"] == "http.response.start":
                started = True
            await send(msg)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _TooLarge:
            if not started:
                await _json(send, 413, "Requisição grande demais.")


class _TooLarge(Exception):
    pass


SECURITY_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"cross-origin-resource-policy", b"same-site"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
    (b"cache-control", b"no-store"),
]
API_CSP = (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'")


class SecurityHeadersMiddleware:
    """Cabeçalhos de segurança em toda resposta. A API só devolve JSON, então a CSP pode ser a mais
    restrita possível (a não ser nas páginas de documentação, quando ligadas)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        is_docs = scope["path"] in ("/docs", "/redoc", "/docs/oauth2-redirect")

        async def add_headers(msg):
            if msg["type"] == "http.response.start":
                existing = {k.lower() for k, _ in msg.get("headers", [])}
                extra = [h for h in SECURITY_HEADERS if h[0] not in existing]
                if not is_docs and API_CSP[0] not in existing:
                    extra.append(API_CSP)
                msg = {**msg, "headers": [*msg.get("headers", []), *extra]}
            await send(msg)

        await self.app(scope, receive, add_headers)


def _clean(value):
    """Tira NaN/Infinity (que quebram o JSON da resposta) dos detalhes de erro."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


async def validation_error_handler(_: Request, exc: RequestValidationError):
    # Não ecoa o valor enviado (input): ele pode ser enorme ou não serializável.
    errors = [{k: _clean(v) for k, v in e.items() if k in ("type", "loc", "msg", "ctx")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


def install(app: FastAPI) -> None:
    configured = _configured_origins()
    # a ordem importa: o último adicionado é o mais externo
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(CSRFMiddleware)
    app.add_middleware(CORSMiddleware,
                       allow_origins=configured,
                       allow_origin_regex=None if configured else DEV_ORIGIN_RE,
                       allow_methods=["GET", "POST", "PUT", "DELETE"],
                       allow_headers=["Content-Type"],
                       max_age=600)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
