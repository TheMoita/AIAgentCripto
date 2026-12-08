"""Initial portable schema for bot_config, signals, orders, and portfolio_snapshots.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-08 00:00:00

"""
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "bot_config",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("singleton_guard", sa.Boolean(), nullable=False),
        sa.Column("trading_mode", sa.String(length=16), nullable=False),
        sa.Column("market_type", sa.String(length=16), nullable=False),
        sa.Column("exchange_id", sa.String(length=32), nullable=False),
        sa.Column("quote_currency", sa.String(length=16), nullable=False),
        sa.Column("pair_whitelist", sa.JSON(), nullable=False),
        sa.Column(
            "max_position_size_pct", sa.Numeric(precision=6, scale=4), nullable=False
        ),
        sa.Column(
            "max_position_size_quote", sa.Numeric(precision=20, scale=8), nullable=True
        ),
        sa.Column("require_stop_loss", sa.Boolean(), nullable=False),
        sa.Column(
            "min_stop_loss_pct", sa.Numeric(precision=6, scale=4), nullable=False
        ),
        sa.Column(
            "max_stop_loss_pct", sa.Numeric(precision=6, scale=4), nullable=False
        ),
        sa.Column(
            "max_daily_drawdown_pct", sa.Numeric(precision=6, scale=4), nullable=False
        ),
        sa.Column("kill_switch", sa.Boolean(), nullable=False),
        sa.Column("kill_switch_reason", sa.Text(), nullable=True),
        sa.Column(
            "kill_switch_triggered_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column("updated_by", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "singleton_guard = TRUE", name="ck_bot_config_singleton_true"
        ),
        sa.CheckConstraint(
            "trading_mode IN ('PAPER', 'TESTNET', 'LIVE')",
            name="ck_bot_config_trading_mode",
        ),
        sa.CheckConstraint("market_type = 'SPOT'", name="ck_bot_config_market_type_spot"),
        sa.CheckConstraint(
            "max_position_size_pct > 0 AND max_position_size_pct <= 1.0000",
            name="ck_bot_config_max_pos_pct",
        ),
        sa.CheckConstraint(
            "max_position_size_quote IS NULL OR max_position_size_quote > 0",
            name="ck_bot_config_max_pos_quote",
        ),
        sa.CheckConstraint(
            "require_stop_loss = TRUE",
            name="ck_bot_config_require_stop_loss_true",
        ),
        sa.CheckConstraint(
            "min_stop_loss_pct > 0 AND min_stop_loss_pct < 1.0000",
            name="ck_bot_config_min_sl_pct",
        ),
        sa.CheckConstraint(
            "max_stop_loss_pct > 0 AND max_stop_loss_pct < 1.0000 "
            "AND max_stop_loss_pct >= min_stop_loss_pct",
            name="ck_bot_config_max_sl_pct",
        ),
        sa.CheckConstraint(
            "max_daily_drawdown_pct > 0 AND max_daily_drawdown_pct < 1.0000",
            name="ck_bot_config_max_drawdown_pct",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("singleton_guard"),
    )

    op.create_table(
        "signals",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("action", sa.String(length=8), nullable=False),
        sa.Column("market_type", sa.String(length=16), nullable=False),
        sa.Column("trading_mode", sa.String(length=16), nullable=False),
        sa.Column("confidence", sa.Numeric(precision=5, scale=4), nullable=False),
        sa.Column("entry_price", sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column("stop_loss_price", sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column("take_profit_price", sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column(
            "requested_size_pct", sa.Numeric(precision=6, scale=4), nullable=True
        ),
        sa.Column(
            "requested_notional_quote", sa.Numeric(precision=20, scale=8), nullable=True
        ),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("raw_ai_payload", sa.JSON(), nullable=False),
        sa.Column("model_name", sa.String(length=64), nullable=True),
        sa.Column("risk_status", sa.String(length=16), nullable=False),
        sa.Column("risk_rejection_reasons", sa.JSON(), nullable=False),
        sa.Column("risk_evaluation", sa.JSON(), nullable=False),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "action IN ('BUY', 'SELL', 'HOLD')", name="ck_signals_action"
        ),
        sa.CheckConstraint("market_type = 'SPOT'", name="ck_signals_market_type_spot"),
        sa.CheckConstraint(
            "trading_mode IN ('PAPER', 'TESTNET', 'LIVE')",
            name="ck_signals_trading_mode",
        ),
        sa.CheckConstraint(
            "confidence >= 0 AND confidence <= 1", name="ck_signals_confidence"
        ),
        sa.CheckConstraint(
            "entry_price IS NULL OR entry_price > 0", name="ck_signals_entry_price"
        ),
        sa.CheckConstraint(
            "stop_loss_price IS NULL OR stop_loss_price > 0",
            name="ck_signals_stop_loss_price",
        ),
        sa.CheckConstraint(
            "take_profit_price IS NULL OR take_profit_price > 0",
            name="ck_signals_take_profit_price",
        ),
        sa.CheckConstraint(
            "requested_size_pct IS NULL OR "
            "(requested_size_pct > 0 AND requested_size_pct <= 1)",
            name="ck_signals_requested_size_pct",
        ),
        sa.CheckConstraint(
            "requested_notional_quote IS NULL OR requested_notional_quote > 0",
            name="ck_signals_requested_notional_quote",
        ),
        sa.CheckConstraint(
            "risk_status IN ('PENDING', 'APPROVED', 'REJECTED')",
            name="ck_signals_risk_status",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_signals_created_at", "signals", ["created_at"], unique=False)
    op.create_index(
        "idx_signals_symbol_created_at",
        "signals",
        ["symbol", "created_at"],
        unique=False,
    )
    op.create_index(
        "idx_signals_risk_status_created_at",
        "signals",
        ["risk_status", "created_at"],
        unique=False,
    )

    op.create_table(
        "orders",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("signal_id", sa.String(length=36), nullable=False),
        sa.Column("trading_mode", sa.String(length=16), nullable=False),
        sa.Column("market_type", sa.String(length=16), nullable=False),
        sa.Column("exchange_id", sa.String(length=32), nullable=False),
        sa.Column("exchange_order_id", sa.String(length=128), nullable=True),
        sa.Column("client_order_id", sa.String(length=128), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("side", sa.String(length=8), nullable=False),
        sa.Column("order_type", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column("filled_quantity", sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column("limit_price", sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column(
            "average_fill_price", sa.Numeric(precision=20, scale=8), nullable=True
        ),
        sa.Column("stop_loss_price", sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column("take_profit_price", sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column("notional_quote", sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column("fee_amount", sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column("fee_currency", sa.String(length=16), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("exchange_response", sa.JSON(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("filled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "trading_mode IN ('PAPER', 'TESTNET', 'LIVE')",
            name="ck_orders_trading_mode",
        ),
        sa.CheckConstraint("market_type = 'SPOT'", name="ck_orders_market_type_spot"),
        sa.CheckConstraint("side IN ('BUY', 'SELL')", name="ck_orders_side"),
        sa.CheckConstraint(
            "order_type IN ('MARKET', 'LIMIT', 'STOP_LOSS_LIMIT')",
            name="ck_orders_order_type",
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'OPEN', 'PARTIALLY_FILLED', 'FILLED', "
            "'CANCELED', 'REJECTED', 'FAILED')",
            name="ck_orders_status",
        ),
        sa.CheckConstraint("quantity > 0", name="ck_orders_quantity"),
        sa.CheckConstraint(
            "filled_quantity >= 0 AND filled_quantity <= quantity",
            name="ck_orders_filled_quantity",
        ),
        sa.CheckConstraint(
            "limit_price IS NULL OR limit_price > 0", name="ck_orders_limit_price"
        ),
        sa.CheckConstraint(
            "average_fill_price IS NULL OR average_fill_price > 0",
            name="ck_orders_average_fill_price",
        ),
        sa.CheckConstraint(
            "stop_loss_price IS NULL OR stop_loss_price > 0",
            name="ck_orders_stop_loss_price",
        ),
        sa.CheckConstraint(
            "take_profit_price IS NULL OR take_profit_price > 0",
            name="ck_orders_take_profit_price",
        ),
        sa.CheckConstraint("notional_quote > 0", name="ck_orders_notional_quote"),
        sa.CheckConstraint("fee_amount >= 0", name="ck_orders_fee_amount"),
        sa.ForeignKeyConstraint(["signal_id"], ["signals.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("client_order_id"),
    )
    op.create_index("idx_orders_signal_id", "orders", ["signal_id"], unique=False)
    op.create_index(
        "idx_orders_symbol_created_at",
        "orders",
        ["symbol", "created_at"],
        unique=False,
    )
    op.create_index(
        "idx_orders_status_created_at",
        "orders",
        ["status", "created_at"],
        unique=False,
    )
    op.create_index(
        "idx_orders_trading_mode_created_at",
        "orders",
        ["trading_mode", "created_at"],
        unique=False,
    )

    op.create_table(
        "portfolio_snapshots",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("trading_mode", sa.String(length=16), nullable=False),
        sa.Column("quote_currency", sa.String(length=16), nullable=False),
        sa.Column(
            "total_equity_quote", sa.Numeric(precision=20, scale=8), nullable=False
        ),
        sa.Column(
            "available_quote_balance", sa.Numeric(precision=20, scale=8), nullable=False
        ),
        sa.Column(
            "allocated_quote_value", sa.Numeric(precision=20, scale=8), nullable=False
        ),
        sa.Column(
            "daily_start_equity_quote",
            sa.Numeric(precision=20, scale=8),
            nullable=False,
        ),
        sa.Column("daily_pnl_quote", sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column(
            "daily_drawdown_pct", sa.Numeric(precision=8, scale=6), nullable=False
        ),
        sa.Column("positions", sa.JSON(), nullable=False),
        sa.Column("snapshot_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "trading_mode IN ('PAPER', 'TESTNET', 'LIVE')",
            name="ck_portfolio_snapshots_trading_mode",
        ),
        sa.CheckConstraint(
            "total_equity_quote >= 0", name="ck_portfolio_snapshots_total_equity"
        ),
        sa.CheckConstraint(
            "available_quote_balance >= 0",
            name="ck_portfolio_snapshots_available_balance",
        ),
        sa.CheckConstraint(
            "allocated_quote_value >= 0",
            name="ck_portfolio_snapshots_allocated_value",
        ),
        sa.CheckConstraint(
            "daily_start_equity_quote >= 0",
            name="ck_portfolio_snapshots_daily_start_equity",
        ),
        sa.CheckConstraint(
            "daily_drawdown_pct >= 0 AND daily_drawdown_pct <= 1",
            name="ck_portfolio_snapshots_daily_drawdown",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_portfolio_snapshots_mode_snapshot_at",
        "portfolio_snapshots",
        ["trading_mode", "snapshot_at"],
        unique=False,
    )
    op.create_index(
        "idx_portfolio_snapshots_snapshot_at",
        "portfolio_snapshots",
        ["snapshot_at"],
        unique=False,
    )

    # Seed mandatory initial singleton config (PAPER + SPOT, kill_switch=False)
    now = datetime.now(timezone.utc)
    bot_config_table = sa.table(
        "bot_config",
        sa.column("id", sa.String(length=36)),
        sa.column("singleton_guard", sa.Boolean()),
        sa.column("trading_mode", sa.String(length=16)),
        sa.column("market_type", sa.String(length=16)),
        sa.column("exchange_id", sa.String(length=32)),
        sa.column("quote_currency", sa.String(length=16)),
        sa.column("pair_whitelist", sa.JSON()),
        sa.column("max_position_size_pct", sa.Numeric(precision=6, scale=4)),
        sa.column("max_position_size_quote", sa.Numeric(precision=20, scale=8)),
        sa.column("require_stop_loss", sa.Boolean()),
        sa.column("min_stop_loss_pct", sa.Numeric(precision=6, scale=4)),
        sa.column("max_stop_loss_pct", sa.Numeric(precision=6, scale=4)),
        sa.column("max_daily_drawdown_pct", sa.Numeric(precision=6, scale=4)),
        sa.column("kill_switch", sa.Boolean()),
        sa.column("kill_switch_reason", sa.Text()),
        sa.column("kill_switch_triggered_at", sa.DateTime(timezone=True)),
        sa.column("updated_by", sa.String(length=64)),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    op.bulk_insert(
        bot_config_table,
        [
            {
                "id": str(uuid.uuid4()),
                "singleton_guard": True,
                "trading_mode": "PAPER",
                "market_type": "SPOT",
                "exchange_id": "binance",
                "quote_currency": "USDT",
                "pair_whitelist": ["BTC/USDT", "ETH/USDT"],
                "max_position_size_pct": Decimal("0.1000"),
                "max_position_size_quote": None,
                "require_stop_loss": True,
                "min_stop_loss_pct": Decimal("0.0050"),
                "max_stop_loss_pct": Decimal("0.1000"),
                "max_daily_drawdown_pct": Decimal("0.0300"),
                "kill_switch": False,
                "kill_switch_reason": None,
                "kill_switch_triggered_at": None,
                "updated_by": "initial_migration",
                "created_at": now,
                "updated_at": now,
            }
        ],
    )


def downgrade() -> None:
    op.drop_index(
        "idx_portfolio_snapshots_snapshot_at", table_name="portfolio_snapshots"
    )
    op.drop_index(
        "idx_portfolio_snapshots_mode_snapshot_at", table_name="portfolio_snapshots"
    )
    op.drop_table("portfolio_snapshots")

    op.drop_index("idx_orders_trading_mode_created_at", table_name="orders")
    op.drop_index("idx_orders_status_created_at", table_name="orders")
    op.drop_index("idx_orders_symbol_created_at", table_name="orders")
    op.drop_index("idx_orders_signal_id", table_name="orders")
    op.drop_table("orders")

    op.drop_index("idx_signals_risk_status_created_at", table_name="signals")
    op.drop_index("idx_signals_symbol_created_at", table_name="signals")
    op.drop_index("idx_signals_created_at", table_name="signals")
    op.drop_table("signals")

    op.drop_table("bot_config")
