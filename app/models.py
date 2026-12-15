from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def _fk_save():
    return mapped_column(ForeignKey("save.id", ondelete="CASCADE"), index=True)


class Save(Base):
    __tablename__ = "save"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_name: Mapped[str] = mapped_column(String(80))
    niche: Mapped[str] = mapped_column(String(20))
    day: Mapped[int] = mapped_column(Integer, default=1)
    cash: Mapped[float] = mapped_column(Float, default=0)
    reputation: Mapped[float] = mapped_column(Float, default=50)
    speed: Mapped[int] = mapped_column(Integer, default=1)
    paused: Mapped[bool] = mapped_column(Boolean, default=True)
    seed: Mapped[int] = mapped_column(Integer, default=0)
    bankrupt: Mapped[bool] = mapped_column(Boolean, default=False)
    # empréstimo bancário inicial (Price: parcela fixa mensal)
    loan_principal: Mapped[float] = mapped_column(Float, default=0)
    loan_balance: Mapped[float] = mapped_column(Float, default=0)
    loan_rate: Mapped[float] = mapped_column(Float, default=0)  # juros ao mês
    loan_payment: Mapped[float] = mapped_column(Float, default=0)
    loan_months_left: Mapped[int] = mapped_column(Integer, default=0)
    energy_kwh: Mapped[float] = mapped_column(Float, default=0)  # consumo acumulado no mês corrente
    # 0 = save antigo (tudo liberado); 1 = peças e categorias precisam ser pesquisadas
    research_v: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class Meta(Base):
    """Chave/valor global (ex.: save ativo)."""
    __tablename__ = "meta"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str] = mapped_column(String(200))


# ---------------------------------------------------------------- mercado
class MaterialIndex(Base):
    __tablename__ = "material_index"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    material: Mapped[str] = mapped_column(String(20))
    index: Mapped[float] = mapped_column(Float, default=1.0)
    shock: Mapped[float] = mapped_column(Float, default=0.0)  # choque temporário (ex.: +0.2)
    shock_days: Mapped[int] = mapped_column(Integer, default=0)
    shock_reason: Mapped[str | None] = mapped_column(String(120), nullable=True)


class SupplierPrice(Base):
    """Preço corrente de cada empresa para cada material."""
    __tablename__ = "supplier_price"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    supplier: Mapped[str] = mapped_column(String(20))
    material: Mapped[str] = mapped_column(String(20))
    price: Mapped[float] = mapped_column(Float)


class PriceHistory(Base):
    __tablename__ = "price_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    day: Mapped[int] = mapped_column(Integer, index=True)
    supplier: Mapped[str] = mapped_column(String(20))
    material: Mapped[str] = mapped_column(String(20))
    price: Mapped[float] = mapped_column(Float)


class ProductMarket(Base):
    """Valor de mercado de referência de um modelo (para um produto de score 100%)."""
    __tablename__ = "product_market"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    model: Mapped[str] = mapped_column(String(60))
    value: Mapped[float] = mapped_column(Float)
    drift: Mapped[float] = mapped_column(Float, default=1.0)


# ---------------------------------------------------------------- loja
class StoreListing(Base):
    __tablename__ = "store_listing"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    model: Mapped[str] = mapped_column(String(60))
    price: Mapped[float] = mapped_column(Float)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    demand_acc: Mapped[float] = mapped_column(Float, default=0.0)


class StoreOrder(Base):
    __tablename__ = "store_order"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    model: Mapped[str] = mapped_column(String(60))
    customer: Mapped[str] = mapped_column(String(80))
    qty: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[float] = mapped_column(Float)
    day_ordered: Mapped[int] = mapped_column(Integer)
    ship_by: Mapped[int] = mapped_column(Integer)
    deliver_by: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="pendente")  # pendente|enviado|entregue|cancelado
    carrier: Mapped[str | None] = mapped_column(String(20), nullable=True)
    freight: Mapped[float] = mapped_column(Float, default=0)
    day_shipped: Mapped[int | None] = mapped_column(Integer, nullable=True)
    arrival_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    late: Mapped[bool] = mapped_column(Boolean, default=False)
    cost: Mapped[float] = mapped_column(Float, default=0)  # custo de produção das unidades enviadas


class MaterialDelivery(Base):
    """Compra avulsa de matéria-prima a caminho da fábrica (já paga)."""
    __tablename__ = "material_delivery"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    supplier: Mapped[str] = mapped_column(String(20))
    material: Mapped[str] = mapped_column(String(20))
    qty: Mapped[float] = mapped_column(Float)
    unit_price: Mapped[float] = mapped_column(Float)
    day_ordered: Mapped[int] = mapped_column(Integer)
    arrival_day: Mapped[int] = mapped_column(Integer)
    delivered: Mapped[bool] = mapped_column(Boolean, default=False)


class Research(Base):
    """Pesquisa de P&D: libera uma categoria (cat:basico) ou uma peça (part:pistao)."""
    __tablename__ = "research"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    key: Mapped[str] = mapped_column(String(40))
    cost: Mapped[float] = mapped_column(Float)
    day_started: Mapped[int] = mapped_column(Integer)
    day_done: Mapped[int] = mapped_column(Integer)
    done: Mapped[bool] = mapped_column(Boolean, default=False)


# ---------------------------------------------------------------- fábrica
class Machine(Base):
    __tablename__ = "machine"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    mtype: Mapped[str] = mapped_column(String(20))
    tier: Mapped[int] = mapped_column(Integer)
    precision: Mapped[float] = mapped_column(Float)
    volume: Mapped[float] = mapped_column(Float)
    operators: Mapped[int] = mapped_column(Integer)
    condition: Mapped[float] = mapped_column(Float, default=100)
    broken: Mapped[bool] = mapped_column(Boolean, default=False)
    purchase_price: Mapped[float] = mapped_column(Float)
    day_bought: Mapped[int] = mapped_column(Integer, default=1)


class Employee(Base):
    __tablename__ = "employee"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    name: Mapped[str] = mapped_column(String(80))
    salary: Mapped[float] = mapped_column(Float)  # mensal
    technical: Mapped[float] = mapped_column(Float)  # especialização técnica -> precisão
    efficiency: Mapped[float] = mapped_column(Float)  # eficiência operacional -> tempo
    quality_control: Mapped[float] = mapped_column(Float)  # controle de qualidade -> defeitos
    machine_id: Mapped[int | None] = mapped_column(ForeignKey("machine.id", ondelete="SET NULL"), nullable=True)
    training_until: Mapped[int | None] = mapped_column(Integer, nullable=True)
    training_skill: Mapped[str | None] = mapped_column(String(20), nullable=True)
    training_gain: Mapped[float] = mapped_column(Float, default=0)
    day_hired: Mapped[int] = mapped_column(Integer, default=1)


class Candidate(Base):
    __tablename__ = "candidate"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    name: Mapped[str] = mapped_column(String(80))
    salary: Mapped[float] = mapped_column(Float)
    technical: Mapped[float] = mapped_column(Float)
    efficiency: Mapped[float] = mapped_column(Float)
    quality_control: Mapped[float] = mapped_column(Float)


class ProductionOrder(Base):
    __tablename__ = "production_order"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    model: Mapped[str] = mapped_column(String(60))
    machine_id: Mapped[int | None] = mapped_column(ForeignKey("machine.id", ondelete="SET NULL"), nullable=True)
    qty: Mapped[int] = mapped_column(Integer)
    work_done: Mapped[float] = mapped_column(Float, default=0)
    produced: Mapped[int] = mapped_column(Integer, default=0)  # unidades finalizadas (boas + defeituosas)
    good: Mapped[int] = mapped_column(Integer, default=0)
    defects: Mapped[int] = mapped_column(Integer, default=0)
    unit_cost: Mapped[float] = mapped_column(Float, default=0)  # custo de insumos por unidade
    component_attrs: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # média dos componentes (montagem)
    status: Mapped[str] = mapped_column(String(20), default="em_producao")  # em_producao|concluida|cancelada
    day_started: Mapped[int] = mapped_column(Integer)
    day_finished: Mapped[int | None] = mapped_column(Integer, nullable=True)
    lot_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


# ---------------------------------------------------------------- inventário
class RawStock(Base):
    __tablename__ = "raw_stock"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    material: Mapped[str] = mapped_column(String(20))
    qty: Mapped[float] = mapped_column(Float, default=0)
    avg_cost: Mapped[float] = mapped_column(Float, default=0)
    new_qty: Mapped[float] = mapped_column(Float, default=0)  # chegou e o jogador ainda não viu


class PartLot(Base):
    __tablename__ = "part_lot"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    model: Mapped[str] = mapped_column(String(60), index=True)
    qty: Mapped[int] = mapped_column(Integer, default=0)
    quality: Mapped[float] = mapped_column(Float)
    durability: Mapped[float] = mapped_column(Float)
    performance: Mapped[float] = mapped_column(Float)
    unit_cost: Mapped[float] = mapped_column(Float)
    day_created: Mapped[int] = mapped_column(Integer)
    produced_total: Mapped[int] = mapped_column(Integer, default=0)


# ---------------------------------------------------------------- contratos
class SupplierContract(Base):
    __tablename__ = "supplier_contract"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    supplier: Mapped[str] = mapped_column(String(20))
    material: Mapped[str] = mapped_column(String(20))
    monthly_volume: Mapped[float] = mapped_column(Float)
    unit_price: Mapped[float] = mapped_column(Float)
    months: Mapped[int] = mapped_column(Integer)
    deliveries_done: Mapped[int] = mapped_column(Integer, default=0)
    day_signed: Mapped[int] = mapped_column(Integer)
    next_delivery: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="ativo")  # ativo|concluido|cancelado|rompido
    day_closed: Mapped[int | None] = mapped_column(Integer, nullable=True)


class AutomakerOffer(Base):
    __tablename__ = "automaker_offer"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    automaker: Mapped[str] = mapped_column(String(20))
    part: Mapped[str] = mapped_column(String(40))
    category: Mapped[str] = mapped_column(String(20))
    qty_per_period: Mapped[int] = mapped_column(Integer)
    periods: Mapped[int] = mapped_column(Integer)
    period_days: Mapped[int] = mapped_column(Integer, default=30)
    min_quality: Mapped[float] = mapped_column(Float)
    min_durability: Mapped[float] = mapped_column(Float)
    min_performance: Mapped[float] = mapped_column(Float)
    unit_price: Mapped[float] = mapped_column(Float)
    expires_day: Mapped[int] = mapped_column(Integer)


class AutomakerContract(Base):
    __tablename__ = "automaker_contract"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    automaker: Mapped[str] = mapped_column(String(20))
    part: Mapped[str] = mapped_column(String(40))
    category: Mapped[str] = mapped_column(String(20))
    qty_per_period: Mapped[int] = mapped_column(Integer)
    periods: Mapped[int] = mapped_column(Integer)
    period_days: Mapped[int] = mapped_column(Integer)
    min_quality: Mapped[float] = mapped_column(Float)
    min_durability: Mapped[float] = mapped_column(Float)
    min_performance: Mapped[float] = mapped_column(Float)
    unit_price: Mapped[float] = mapped_column(Float)
    day_signed: Mapped[int] = mapped_column(Integer)
    current_period: Mapped[int] = mapped_column(Integer, default=1)
    period_end: Mapped[int] = mapped_column(Integer)
    delivered_period: Mapped[int] = mapped_column(Integer, default=0)
    delivered_total: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="ativo")  # ativo|concluido|cancelado
    day_closed: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Penalty(Base):
    __tablename__ = "penalty"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    contract_kind: Mapped[str] = mapped_column(String(20))  # fornecedor|montadora
    contract_id: Mapped[int] = mapped_column(Integer)
    counterparty: Mapped[str] = mapped_column(String(80))
    reason: Mapped[str] = mapped_column(String(200))
    amount: Mapped[float] = mapped_column(Float)
    reputation_loss: Mapped[float] = mapped_column(Float, default=0)
    day: Mapped[int] = mapped_column(Integer)


# ---------------------------------------------------------------- finanças
class Ledger(Base):
    __tablename__ = "ledger"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    day: Mapped[int] = mapped_column(Integer, index=True)
    category: Mapped[str] = mapped_column(String(30))
    amount: Mapped[float] = mapped_column(Float)
    description: Mapped[str] = mapped_column(String(200))


class CashSnapshot(Base):
    __tablename__ = "cash_snapshot"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    day: Mapped[int] = mapped_column(Integer)
    cash: Mapped[float] = mapped_column(Float)
    reputation: Mapped[float] = mapped_column(Float)
    inventory_value: Mapped[float] = mapped_column(Float, default=0)


class Event(Base):
    """Feed de notícias/notificações do jogo."""
    __tablename__ = "event"
    id: Mapped[int] = mapped_column(primary_key=True)
    save_id: Mapped[int] = _fk_save()
    day: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))  # info|alerta|sucesso|mercado
    message: Mapped[str] = mapped_column(String(300))
