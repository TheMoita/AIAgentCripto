"""Portable SQLAlchemy 2.0 ORM models (SQLite-first, PostgreSQL-ready)."""

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _utc_today_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _new_uuid() -> str:
    return str(uuid.uuid4())


class BotConfigRow(Base):
    """Singleton bot configuration and risk guard state (aligned with SPEC.md Section 4)."""

    __tablename__ = "bot_config"
    __table_args__ = (
        CheckConstraint("singleton_guard = TRUE", name="ck_bot_config_singleton_true"),
        CheckConstraint(
            "trading_mode IN ('PAPER', 'TESTNET', 'LIVE')",
            name="ck_bot_config_trading_mode",
        ),
        CheckConstraint("market_type = 'SPOT'", name="ck_bot_config_market_type_spot"),
        CheckConstraint(
            "max_position_size_pct > 0 AND max_position_size_pct <= 1.0000",
            name="ck_bot_config_max_pos_pct",
        ),
        CheckConstraint(
            "max_position_size_quote IS NULL OR max_position_size_quote > 0",
            name="ck_bot_config_max_pos_quote",
        ),
        CheckConstraint(
            "max_open_positions >= 1", name="ck_bot_config_max_open_positions"
        ),
        CheckConstraint(
            "require_stop_loss = TRUE",
            name="ck_bot_config_require_stop_loss_true",
        ),
        CheckConstraint(
            "min_stop_loss_pct > 0 AND min_stop_loss_pct < 1.0000",
            name="ck_bot_config_min_sl_pct",
        ),
        CheckConstraint(
            "max_stop_loss_pct > 0 AND max_stop_loss_pct < 1.0000 "
            "AND max_stop_loss_pct >= min_stop_loss_pct",
            name="ck_bot_config_max_sl_pct",
        ),
        CheckConstraint(
            "min_risk_reward_ratio > 0", name="ck_bot_config_min_rr_ratio"
        ),
        CheckConstraint(
            "max_daily_drawdown_pct > 0 AND max_daily_drawdown_pct < 1.0000",
            name="ck_bot_config_max_drawdown_pct",
        ),
        CheckConstraint(
            "symbol_cooldown_minutes >= 0", name="ck_bot_config_symbol_cooldown"
        ),
        CheckConstraint(
            "min_confidence >= 0 AND min_confidence <= 1",
            name="ck_bot_config_min_confidence",
        ),
        CheckConstraint(
            "execution_mode IN ('COPILOT', 'AUTONOMOUS')",
            name="ck_bot_config_execution_mode",
        ),
        CheckConstraint(
            "signal_ttl_minutes >= 1", name="ck_bot_config_signal_ttl_minutes"
        ),
        CheckConstraint(
            "sl_cooldown_hours >= 0", name="ck_bot_config_sl_cooldown_hours"
        ),
        CheckConstraint(
            "universe_mode IN ('WHITELIST', 'DYNAMIC_SCANNER')",
            name="ck_bot_config_universe_mode",
        ),
        CheckConstraint(
            "scanner_max_candidates >= 1 AND scanner_max_candidates <= 20",
            name="ck_bot_config_scanner_max_candidates",
        ),
        CheckConstraint(
            "scanner_min_volume_usdt > 0",
            name="ck_bot_config_scanner_min_volume_usdt",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    singleton_guard: Mapped[bool] = mapped_column(
        Boolean, nullable=False, unique=True, default=True
    )
    trading_mode: Mapped[str] = mapped_column(
        String(16), nullable=False, default="PAPER"
    )
    market_type: Mapped[str] = mapped_column(String(16), nullable=False, default="SPOT")
    exchange_id: Mapped[str] = mapped_column(
        String(32), nullable=False, default="binance"
    )
    quote_currency: Mapped[str] = mapped_column(
        String(16), nullable=False, default="USDT"
    )
    pair_whitelist: Mapped[List[str]] = mapped_column(
        JSON, nullable=False, default=lambda: ["BTC/USDT", "ETH/USDT", "SOL/USDT"]
    )
    max_position_size_pct: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("0.10000000")
    )
    max_position_size_quote: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    max_open_positions: Mapped[int] = mapped_column(
        Integer, nullable=False, default=3
    )
    require_stop_loss: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    min_stop_loss_pct: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("0.01000000")
    )
    max_stop_loss_pct: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("0.08000000")
    )
    min_risk_reward_ratio: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("1.50000000")
    )
    max_daily_drawdown_pct: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("0.03000000")
    )
    symbol_cooldown_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=240
    )
    min_confidence: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("0.65000000")
    )
    execution_mode: Mapped[str] = mapped_column(
        String(16), nullable=False, default="COPILOT"
    )
    signal_ttl_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=30
    )
    sl_cooldown_hours: Mapped[int] = mapped_column(
        Integer, nullable=False, default=8
    )
    universe_mode: Mapped[str] = mapped_column(
        String(24), nullable=False, default="WHITELIST"
    )
    scanner_max_candidates: Mapped[int] = mapped_column(
        Integer, nullable=False, default=4
    )
    scanner_min_volume_usdt: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("50000000.00000000")
    )
    kill_switch: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    pause_new_entries: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    kill_switch_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    kill_switch_triggered_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_by: Mapped[str] = mapped_column(
        String(64), nullable=False, default="system"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class SignalRow(Base):
    """Trading signals with full SPEC.md Section 2 state machine and RiskEngine audit."""

    __tablename__ = "signals"
    __table_args__ = (
        CheckConstraint(
            "action IN ('BUY', 'SELL', 'HOLD')", name="ck_signals_action"
        ),
        CheckConstraint("market_type = 'SPOT'", name="ck_signals_market_type_spot"),
        CheckConstraint(
            "trading_mode IN ('PAPER', 'TESTNET', 'LIVE')",
            name="ck_signals_trading_mode",
        ),
        CheckConstraint(
            "confidence >= 0 AND confidence <= 1", name="ck_signals_confidence"
        ),
        CheckConstraint(
            "entry_price IS NULL OR entry_price > 0", name="ck_signals_entry_price"
        ),
        CheckConstraint(
            "reference_price IS NULL OR reference_price > 0",
            name="ck_signals_reference_price",
        ),
        CheckConstraint(
            "stop_loss_price IS NULL OR stop_loss_price > 0",
            name="ck_signals_stop_loss_price",
        ),
        CheckConstraint(
            "take_profit_price IS NULL OR take_profit_price > 0",
            name="ck_signals_take_profit_price",
        ),
        CheckConstraint(
            "stop_loss_pct IS NULL OR (stop_loss_pct > 0 AND stop_loss_pct < 1)",
            name="ck_signals_stop_loss_pct",
        ),
        CheckConstraint(
            "take_profit_pct IS NULL OR take_profit_pct > 0",
            name="ck_signals_take_profit_pct",
        ),
        CheckConstraint(
            "requested_size_pct IS NULL OR "
            "(requested_size_pct > 0 AND requested_size_pct <= 1)",
            name="ck_signals_requested_size_pct",
        ),
        CheckConstraint(
            "requested_notional_quote IS NULL OR requested_notional_quote > 0",
            name="ck_signals_requested_notional_quote",
        ),
        CheckConstraint(
            "risk_status IN ('PENDING', 'APPROVED', 'REJECTED')",
            name="ck_signals_risk_status",
        ),
        CheckConstraint(
            "status IN ('PENDING_RISK', 'BLOCKED_BY_RISK', 'PENDING_APPROVAL', "
            "'EXPIRED', 'REJECTED_BY_USER', 'APPROVED', 'EXECUTED', 'EXECUTION_FAILED')",
            name="ck_signals_status",
        ),
        Index("idx_signals_created_at", "created_at"),
        Index("idx_signals_symbol_created_at", "symbol", "created_at"),
        Index("idx_signals_risk_status_created_at", "risk_status", "created_at"),
        Index("idx_signals_status_created_at", "status", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(8), nullable=False)
    timeframe: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    market_type: Mapped[str] = mapped_column(String(16), nullable=False, default="SPOT")
    trading_mode: Mapped[str] = mapped_column(
        String(16), nullable=False, default="PAPER"
    )
    confidence: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    entry_price: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    reference_price: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    stop_loss_price: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    take_profit_price: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    stop_loss_pct: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    take_profit_pct: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    requested_size_pct: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    requested_notional_quote: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    raw_ai_payload: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    model_name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="PENDING_RISK"
    )
    risk_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="PENDING"
    )
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    risk_rejection_reasons: Mapped[List[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    risk_evaluation: Mapped[Dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    evaluated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    decided_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class OrderRow(Base):
    """Spot orders with unique signal_id idempotency (1 signal -> max 1 order)."""

    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(
            "trading_mode IN ('PAPER', 'TESTNET', 'LIVE')",
            name="ck_orders_trading_mode",
        ),
        CheckConstraint("market_type = 'SPOT'", name="ck_orders_market_type_spot"),
        CheckConstraint("side IN ('BUY', 'SELL')", name="ck_orders_side"),
        CheckConstraint(
            "order_type IN ('MARKET', 'LIMIT', 'STOP_LOSS_LIMIT')",
            name="ck_orders_order_type",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'OPEN', 'PARTIALLY_FILLED', 'FILLED', "
            "'CANCELED', 'REJECTED', 'FAILED')",
            name="ck_orders_status",
        ),
        CheckConstraint(
            "trigger_source IN ('SIGNAL', 'STOP_LOSS', 'TAKE_PROFIT', 'MANUAL')",
            name="ck_orders_trigger_source",
        ),
        CheckConstraint("quantity > 0", name="ck_orders_quantity"),
        CheckConstraint(
            "filled_quantity >= 0 AND filled_quantity <= quantity",
            name="ck_orders_filled_quantity",
        ),
        CheckConstraint(
            "limit_price IS NULL OR limit_price > 0", name="ck_orders_limit_price"
        ),
        CheckConstraint(
            "average_fill_price IS NULL OR average_fill_price > 0",
            name="ck_orders_average_fill_price",
        ),
        CheckConstraint(
            "stop_loss_price IS NULL OR stop_loss_price > 0",
            name="ck_orders_stop_loss_price",
        ),
        CheckConstraint(
            "take_profit_price IS NULL OR take_profit_price > 0",
            name="ck_orders_take_profit_price",
        ),
        CheckConstraint("notional_quote > 0", name="ck_orders_notional_quote"),
        CheckConstraint("fee >= 0", name="ck_orders_fee"),
        Index("idx_orders_signal_id", "signal_id"),
        Index("idx_orders_symbol_created_at", "symbol", "created_at"),
        Index("idx_orders_status_created_at", "status", "created_at"),
        Index("idx_orders_trading_mode_created_at", "trading_mode", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    signal_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("signals.id", ondelete="RESTRICT"),
        nullable=True,
        unique=True,
    )
    trigger_source: Mapped[str] = mapped_column(
        String(24), nullable=False, default="SIGNAL"
    )
    trading_mode: Mapped[str] = mapped_column(
        String(16), nullable=False, default="PAPER"
    )
    market_type: Mapped[str] = mapped_column(String(16), nullable=False, default="SPOT")
    exchange_id: Mapped[str] = mapped_column(
        String(32), nullable=False, default="binance"
    )
    exchange_order_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    client_order_id: Mapped[str] = mapped_column(
        String(128), nullable=False, unique=True
    )
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    order_type: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING")
    quantity: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    filled_quantity: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("0")
    )
    limit_price: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    average_fill_price: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    stop_loss_price: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    take_profit_price: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    notional_quote: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    fee: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("0")
    )
    fee_currency: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    exchange_response: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True
    )
    submitted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    filled_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class PortfolioSnapshotRow(Base):
    """Periodic portfolio equity and daily drawdown snapshots."""

    __tablename__ = "portfolio_snapshots"
    __table_args__ = (
        CheckConstraint(
            "trading_mode IN ('PAPER', 'TESTNET', 'LIVE')",
            name="ck_portfolio_snapshots_trading_mode",
        ),
        CheckConstraint(
            "total_equity_quote >= 0", name="ck_portfolio_snapshots_total_equity"
        ),
        CheckConstraint(
            "available_quote_balance >= 0",
            name="ck_portfolio_snapshots_available_balance",
        ),
        CheckConstraint(
            "allocated_quote_value >= 0",
            name="ck_portfolio_snapshots_allocated_value",
        ),
        CheckConstraint(
            "daily_start_equity_quote >= 0",
            name="ck_portfolio_snapshots_daily_start_equity",
        ),
        CheckConstraint(
            "daily_drawdown_pct >= 0 AND daily_drawdown_pct <= 1",
            name="ck_portfolio_snapshots_daily_drawdown",
        ),
        Index(
            "idx_portfolio_snapshots_mode_snapshot_at",
            "trading_mode",
            "snapshot_at",
        ),
        Index("idx_portfolio_snapshots_snapshot_at", "snapshot_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    trading_mode: Mapped[str] = mapped_column(
        String(16), nullable=False, default="PAPER"
    )
    quote_currency: Mapped[str] = mapped_column(
        String(16), nullable=False, default="USDT"
    )
    total_equity_quote: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    available_quote_balance: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False
    )
    allocated_quote_value: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("0")
    )
    daily_start_equity_quote: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False
    )
    daily_pnl_quote: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("0")
    )
    daily_drawdown_pct: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("0")
    )
    positions: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    snapshot_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class PaperAccountRow(Base):
    """Persisted Paper Trading singleton quote account state."""

    __tablename__ = "paper_accounts"
    __table_args__ = (
        CheckConstraint("singleton_guard = TRUE", name="ck_paper_accounts_singleton"),
        CheckConstraint(
            "initial_balance_quote > 0", name="ck_paper_accounts_initial_balance"
        ),
        CheckConstraint(
            "available_quote_balance >= 0", name="ck_paper_accounts_available_balance"
        ),
        CheckConstraint(
            "daily_start_equity_quote > 0", name="ck_paper_accounts_daily_start"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    singleton_guard: Mapped[bool] = mapped_column(
        Boolean, nullable=False, unique=True, default=True
    )
    quote_currency: Mapped[str] = mapped_column(
        String(16), nullable=False, default="USDT"
    )
    initial_balance_quote: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("1000.00000000")
    )
    available_quote_balance: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("1000.00000000")
    )
    daily_start_equity_quote: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("1000.00000000")
    )
    daily_start_date: Mapped[str] = mapped_column(
        String(10), nullable=False, default=_utc_today_str
    )
    realized_pnl_quote: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("0")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class PaperPositionRow(Base):
    """Persisted Spot positions held in Paper Trading mode."""

    __tablename__ = "paper_positions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('OPEN', 'CLOSED')", name="ck_paper_positions_status"
        ),
        CheckConstraint("quantity > 0", name="ck_paper_positions_quantity"),
        CheckConstraint("entry_price > 0", name="ck_paper_positions_entry_price"),
        CheckConstraint("cost_basis_quote > 0", name="ck_paper_positions_cost_basis"),
        CheckConstraint(
            "stop_loss_price IS NULL OR stop_loss_price > 0",
            name="ck_paper_positions_sl_price",
        ),
        CheckConstraint(
            "take_profit_price IS NULL OR take_profit_price > 0",
            name="ck_paper_positions_tp_price",
        ),
        CheckConstraint(
            "close_reason IS NULL OR "
            "close_reason IN ('MANUAL', 'SIGNAL', 'STOP_LOSS', 'TAKE_PROFIT')",
            name="ck_paper_positions_close_reason",
        ),
        CheckConstraint(
            "exit_price IS NULL OR exit_price > 0",
            name="ck_paper_positions_exit_price",
        ),
        Index("idx_paper_positions_status", "status"),
        Index("idx_paper_positions_symbol_status", "symbol", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="OPEN")
    quantity: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    entry_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    cost_basis_quote: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    stop_loss_price: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    take_profit_price: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    opened_order_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("orders.id", ondelete="RESTRICT"), nullable=True
    )
    closed_order_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("orders.id", ondelete="RESTRICT"), nullable=True
    )
    close_reason: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    universe_source: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    exit_price: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    realized_pnl_quote: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    closed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class AgentRunRow(Base):
    """Audit trail of every AI agent invocation (success, validation/provider error, skipped)."""

    __tablename__ = "agent_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('SUCCESS', 'VALIDATION_ERROR', 'PROVIDER_ERROR', 'SKIPPED')",
            name="ck_agent_runs_status",
        ),
        CheckConstraint("latency_ms >= 0", name="ck_agent_runs_latency_ms"),
        Index("idx_agent_runs_created_at", "created_at"),
        Index("idx_agent_runs_symbol_created_at", "symbol", "created_at"),
        Index("idx_agent_runs_status_created_at", "status", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(16), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model_name: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    input_context_json: Mapped[Dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    raw_output_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    prompt_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    thoughts_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    signal_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("signals.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
