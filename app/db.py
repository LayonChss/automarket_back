from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DB_PATH = Path(os.environ.get("AUTOMARKET_DB", Path(__file__).resolve().parent.parent / "automarket.db"))

engine = create_engine(
    f"sqlite:///{DB_PATH}",
    connect_args={"check_same_thread": False},
)


@event.listens_for(engine, "connect")
def _sqlite_pragmas(dbapi_conn, _):
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA foreign_keys=ON")
    cur.close()


SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def init_db() -> None:
    from . import models  # noqa: F401  (registra as tabelas)

    Base.metadata.create_all(engine)
    _migrate()


# colunas adicionadas depois da primeira versão: (tabela, coluna, tipo SQL com default)
_NEW_COLUMNS = [
    ("save", "loan_principal", "FLOAT DEFAULT 0"),
    ("save", "loan_balance", "FLOAT DEFAULT 0"),
    ("save", "loan_rate", "FLOAT DEFAULT 0"),
    ("save", "loan_payment", "FLOAT DEFAULT 0"),
    ("save", "loan_months_left", "INTEGER DEFAULT 0"),
    ("save", "energy_kwh", "FLOAT DEFAULT 0"),
    ("store_order", "cost", "FLOAT DEFAULT 0"),
    ("save", "research_v", "INTEGER DEFAULT 0"),
    ("raw_stock", "new_qty", "FLOAT DEFAULT 0"),
]


def _migrate() -> None:
    """Adiciona em bancos antigos as colunas que o create_all não cria."""
    with engine.begin() as conn:
        for table, col, ddl in _NEW_COLUMNS:
            cols = {r[1] for r in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            if col not in cols:
                conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
