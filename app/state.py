"""Estado do servidor: save ativo, trava global e loop de ticks em tempo real."""
from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from contextlib import contextmanager

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .db import SessionLocal
from .engine.tick import run_partial, run_tick
from .models import Meta, Save

log = logging.getLogger("automarket")

TICK_SECONDS = float(os.environ.get("AUTOMARKET_TICK_SECONDS", "10"))  # 1 dia de jogo em 1x
IDLE_TIMEOUT = 15.0  # sem polling do cliente por esse tempo → o tempo não avança

LOCK = threading.RLock()
_last_poll = 0.0
_last_check = time.monotonic()
_progress = 0.0  # fração do dia atual já decorrida (0..1)


def touch_poll() -> None:
    global _last_poll
    _last_poll = time.monotonic()


def day_progress() -> float:
    return round(min(1.0, _progress), 3)


def day_seconds(save: Save) -> float:
    return TICK_SECONDS / max(1, save.speed)


def reset_progress() -> None:
    global _progress
    _progress = 0.0


def get_active_id(db: Session) -> int | None:
    row = db.get(Meta, "active_save")
    return int(row.value) if row else None


def set_active_id(db: Session, save_id: int | None) -> None:
    row = db.get(Meta, "active_save")
    if save_id is None:
        if row:
            db.delete(row)
        return
    reset_progress()
    if row:
        row.value = str(save_id)
    else:
        db.add(Meta(key="active_save", value=str(save_id)))


@contextmanager
def session():
    with LOCK:
        db = SessionLocal()
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()


@contextmanager
def game():
    """Sessão + save ativo. 409 se não houver jogo carregado."""
    with session() as db:
        sid = get_active_id(db)
        save = db.get(Save, sid) if sid else None
        if save is None:
            raise HTTPException(status_code=409, detail="Nenhum jogo carregado.")
        yield db, save


def tick_once() -> bool:
    """Acumula o tempo decorrido e executa um tick quando o dia completa. Retorna True se avançou."""
    global _last_check, _progress
    now = time.monotonic()
    dt, _last_check = now - _last_check, now
    with session() as db:
        sid = get_active_id(db)
        save = db.get(Save, sid) if sid else None
        if save is None or save.paused or save.bankrupt or now - _last_poll > IDLE_TIMEOUT:
            return False
        step = min(dt, 1.0) / day_seconds(save)
        before = _progress
        _progress += step
        # produção contínua: a parte do dia que coube antes da virada
        run_partial(db, save, min(_progress, 1.0) - before, salt=int(before * 10_000))
        if _progress < 1.0:
            return False
        overflow = _progress - 1.0
        _progress = 0.0
        run_tick(db, save, produce=False)
        if overflow > 0:
            _progress = overflow
            run_partial(db, save, overflow, salt=1)
        return True


async def tick_loop() -> None:
    while True:
        try:
            await asyncio.to_thread(tick_once)
        except Exception:  # noqa: BLE001 — o loop nunca pode morrer
            log.exception("Erro no tick")
        await asyncio.sleep(0.2)
