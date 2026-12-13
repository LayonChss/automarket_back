from __future__ import annotations

import asyncio
import contextlib
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .db import init_db
from .engine.common import GameError
from .routers import contracts, data, factory, game, market
from .state import tick_loop


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    task = None
    if os.environ.get("AUTOMARKET_NO_LOOP") != "1":
        task = asyncio.create_task(tick_loop())
    yield
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="AutoMarket API", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(GameError)
async def game_error_handler(_: Request, exc: GameError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


for r in (game.router, market.router, factory.router, contracts.router, data.router):
    app.include_router(r, prefix="/api")


@app.get("/api/health")
def health():
    return {"ok": True}
