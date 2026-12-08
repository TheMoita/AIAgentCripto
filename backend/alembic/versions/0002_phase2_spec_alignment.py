"""Phase 2 SPEC.md alignment: bot_config params, signal states, order idempotency, paper state.

Revision ID: 0002_phase2_spec_alignment
Revises: 0001_initial_schema
Create Date: 2026-12-08 01:00:00

"""
import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0002_phase2_spec_alignment"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Align bot_config with SPEC.md Section 4
    with op.batch_alter_table("bot_config", recreate="always") as batch_op:
        batch_op.alter_column(
            "max_position_size_pct",
            existing_type=sa.Numeric(precision=6, scale=4),
            type_=sa.Numeric(precision=20, scale=8),
            existing_nullable=False,
        )
        batch_op.alter_column(
            "min_stop_loss_pct",
            existing_type=sa.Numeric(precision=6, scale=4),
            type_=sa.Numeric(precision=20, scale=8),
            existing_nullable=False,
        )
        batch_op.alter_column(
            "max_stop_loss_pct",
            existing_type=sa.Numeric(precision=6, scale=4),
            type_=sa.Numeric(precision=20, scale=8),
            existing_nullable=False,
        )
        batch_op.alter_column(
            "max_daily_drawdown_pct",
            existing_type=sa.Numeric(precision=6, scale=4),
            type_=sa.Numeric(precision=20, scale=8),
            existing_nullable=False,
        )
        batch_op.add_column(
            sa.Column(
                "max_open_positions",
                sa.Integer(),
                nullable=False,
                server_default="3",
            )
        )
        batch_op.add_column(
            sa.Column(
                "min_risk_reward_ratio",
                sa.Numeric(precision=20, scale=8),
                nullable=False,
                server_default="1.50000000",
            )
        )
        batch_op.add_column(
            sa.Column(
                "symbol_cooldown_minutes",
                sa.Integer(),
                nullable=False,
                server_default="240",
            )
        )
        batch_op.add_column(
            sa.Column(
                "min_confidence",
                sa.Numeric(precision=20, scale=8),
                nullable=False,
                server_default="0.65000000",
            )
        )
        batch_op.add_column(
            sa.Column(
                "execution_mode",
                sa.String(length=16),
                nullable=False,
                server_default="COPILOT",
            )
        )
        batch_op.add_column(
            sa.Column(
                "signal_ttl_minutes",
                sa.Integer(),
                nullable=False,
                server_default="30",
            )
        )
        batch_op.create_check_constraint(
            "ck_bot_config_max_open_positions", "max_open_positions >= 1"
        )
        batch_op.create_check_constraint(
            "ck_bot_config_min_rr_ratio", "min_risk_reward_ratio > 0"
        )
        batch_op.create_check_constraint(
            "ck_bot_config_symbol_cooldown", "symbol_cooldown_minutes >= 0"
        )
        batch_op.create_check_constraint(
            "ck_bot_config_min_confidence",
            "min_confidence >= 0 AND min_confidence <= 1",
        )
        batch_op.create_check_constraint(
            "ck_bot_config_execution_mode",
            "execution_mode IN ('COPILOT', 'AUTONOMOUS')",
        )
        batch_op.create_check_constraint(
            "ck_bot_config_signal_ttl_minutes", "signal_ttl_minutes >= 1"
        )

    # Update initial seeded bot_config row to SPEC.md Section 4 conservative defaults
    op.execute(
        sa.text(
            "UPDATE bot_config "
            "SET pair_whitelist = :whitelist, "
            "    min_stop_loss_pct = :min_sl, "
            "    max_stop_loss_pct = :max_sl "
            "WHERE updated_by = 'initial_migration'"
        ).bindparams(
            whitelist=json.dumps(["BTC/USDT", "ETH/USDT", "SOL/USDT"]),
            min_sl=Decimal("0.01000000"),
            max_sl=Decimal("0.08000000"),
        )
    )

    # 2. Align signals with SPEC.md Section 2 state machine & Section 3 contract
    with op.batch_alter_table("signals", recreate="always") as batch_op:
        batch_op.alter_column(
            "confidence",
            existing_type=sa.Numeric(precision=5, scale=4),
            type_=sa.Numeric(precision=20, scale=8),
            existing_nullable=False,
        )
        batch_op.alter_column(
            "requested_size_pct",
            existing_type=sa.Numeric(precision=6, scale=4),
            type_=sa.Numeric(precision=20, scale=8),
            existing_nullable=True,
        )
        batch_op.add_column(
            sa.Column("timeframe", sa.String(length=16), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "stop_loss_pct", sa.Numeric(precision=20, scale=8), nullable=True
            )
        )
        batch_op.add_column(
            sa.Column(
                "take_profit_pct", sa.Numeric(precision=20, scale=8), nullable=True
            )
        )
        batch_op.add_column(
            sa.Column(
                "status",
                sa.String(length=24),
                nullable=False,
                server_default="PENDING_RISK",
            )
        )
        batch_op.add_column(
            sa.Column("rejection_reason", sa.Text(), nullable=True)
        )
        batch_op.add_column(
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.create_check_constraint(
            "ck_signals_stop_loss_pct",
            "stop_loss_pct IS NULL OR (stop_loss_pct > 0 AND stop_loss_pct < 1)",
        )
        batch_op.create_check_constraint(
            "ck_signals_take_profit_pct",
            "take_profit_pct IS NULL OR take_profit_pct > 0",
        )
        batch_op.create_check_constraint(
            "ck_signals_status",
            "status IN ('PENDING_RISK', 'BLOCKED_BY_RISK', 'PENDING_APPROVAL', "
            "'EXPIRED', 'REJECTED_BY_USER', 'APPROVED', 'EXECUTED', 'EXECUTION_FAILED')",
        )
    op.create_index(
        "idx_signals_status_created_at",
        "signals",
        ["status", "created_at"],
        unique=False,
    )

    # 3. Align orders: UNIQUE(signal_id), trigger_source, fee column
    with op.batch_alter_table("orders", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_orders_fee_amount", type_="check")
        batch_op.alter_column(
            "fee_amount",
            new_column_name="fee",
            existing_type=sa.Numeric(precision=20, scale=8),
            existing_nullable=False,
        )
        batch_op.alter_column(
            "signal_id",
            existing_type=sa.String(length=36),
            nullable=True,
        )
        batch_op.add_column(
            sa.Column(
                "trigger_source",
                sa.String(length=24),
                nullable=False,
                server_default="SIGNAL",
            )
        )
        batch_op.create_check_constraint("ck_orders_fee", "fee >= 0")
        batch_op.create_check_constraint(
            "ck_orders_trigger_source",
            "trigger_source IN ('SIGNAL', 'STOP_LOSS', 'TAKE_PROFIT', 'MANUAL')",
        )
        batch_op.create_unique_constraint("uq_orders_signal_id", ["signal_id"])

    # 4. Align portfolio_snapshots precision
    with op.batch_alter_table("portfolio_snapshots", recreate="always") as batch_op:
        batch_op.alter_column(
            "daily_drawdown_pct",
            existing_type=sa.Numeric(precision=8, scale=6),
            type_=sa.Numeric(precision=20, scale=8),
            existing_nullable=False,
        )

    # 5. Create paper_accounts & paper_positions tables
    op.create_table(
        "paper_accounts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("singleton_guard", sa.Boolean(), nullable=False),
        sa.Column("quote_currency", sa.String(length=16), nullable=False),
        sa.Column(
            "initial_balance_quote", sa.Numeric(precision=20, scale=8), nullable=False
        ),
        sa.Column(
            "available_quote_balance", sa.Numeric(precision=20, scale=8), nullable=False
        ),
        sa.Column(
            "daily_start_equity_quote",
            sa.Numeric(precision=20, scale=8),
            nullable=False,
        ),
        sa.Column("daily_start_date", sa.String(length=10), nullable=False),
        sa.Column(
            "realized_pnl_quote", sa.Numeric(precision=20, scale=8), nullable=False
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "singleton_guard = TRUE", name="ck_paper_accounts_singleton"
        ),
        sa.CheckConstraint(
            "initial_balance_quote > 0", name="ck_paper_accounts_initial_balance"
        ),
        sa.CheckConstraint(
            "available_quote_balance >= 0",
            name="ck_paper_accounts_available_balance",
        ),
        sa.CheckConstraint(
            "daily_start_equity_quote > 0", name="ck_paper_accounts_daily_start"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("singleton_guard"),
    )

    op.create_table(
        "paper_positions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column("entry_price", sa.Numeric(precision=20, scale=8), nullable=False),
        sa.Column(
            "cost_basis_quote", sa.Numeric(precision=20, scale=8), nullable=False
        ),
        sa.Column("stop_loss_price", sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column(
            "take_profit_price", sa.Numeric(precision=20, scale=8), nullable=True
        ),
        sa.Column("opened_order_id", sa.String(length=36), nullable=True),
        sa.Column("closed_order_id", sa.String(length=36), nullable=True),
        sa.Column("close_reason", sa.String(length=32), nullable=True),
        sa.Column("exit_price", sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column(
            "realized_pnl_quote", sa.Numeric(precision=20, scale=8), nullable=True
        ),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('OPEN', 'CLOSED')", name="ck_paper_positions_status"
        ),
        sa.CheckConstraint("quantity > 0", name="ck_paper_positions_quantity"),
        sa.CheckConstraint("entry_price > 0", name="ck_paper_positions_entry_price"),
        sa.CheckConstraint(
            "cost_basis_quote > 0", name="ck_paper_positions_cost_basis"
        ),
        sa.CheckConstraint(
            "stop_loss_price IS NULL OR stop_loss_price > 0",
            name="ck_paper_positions_sl_price",
        ),
        sa.CheckConstraint(
            "take_profit_price IS NULL OR take_profit_price > 0",
            name="ck_paper_positions_tp_price",
        ),
        sa.CheckConstraint(
            "close_reason IS NULL OR "
            "close_reason IN ('MANUAL', 'SIGNAL', 'STOP_LOSS', 'TAKE_PROFIT')",
            name="ck_paper_positions_close_reason",
        ),
        sa.CheckConstraint(
            "exit_price IS NULL OR exit_price > 0",
            name="ck_paper_positions_exit_price",
        ),
        sa.ForeignKeyConstraint(["opened_order_id"], ["orders.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["closed_order_id"], ["orders.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_paper_positions_status", "paper_positions", ["status"], unique=False
    )
    op.create_index(
        "idx_paper_positions_symbol_status",
        "paper_positions",
        ["symbol", "status"],
        unique=False,
    )

    now = datetime.now(timezone.utc)
    paper_accounts_table = sa.table(
        "paper_accounts",
        sa.column("id", sa.String(length=36)),
        sa.column("singleton_guard", sa.Boolean()),
        sa.column("quote_currency", sa.String(length=16)),
        sa.column("initial_balance_quote", sa.Numeric(precision=20, scale=8)),
        sa.column("available_quote_balance", sa.Numeric(precision=20, scale=8)),
        sa.column("daily_start_equity_quote", sa.Numeric(precision=20, scale=8)),
        sa.column("daily_start_date", sa.String(length=10)),
        sa.column("realized_pnl_quote", sa.Numeric(precision=20, scale=8)),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    op.bulk_insert(
        paper_accounts_table,
        [
            {
                "id": str(uuid.uuid4()),
                "singleton_guard": True,
                "quote_currency": "USDT",
                "initial_balance_quote": Decimal("1000.00000000"),
                "available_quote_balance": Decimal("1000.00000000"),
                "daily_start_equity_quote": Decimal("1000.00000000"),
                "daily_start_date": now.strftime("%Y-%m-%d"),
                "realized_pnl_quote": Decimal("0"),
                "created_at": now,
                "updated_at": now,
            }
        ],
    )


def downgrade() -> None:
    op.drop_index("idx_paper_positions_symbol_status", table_name="paper_positions")
    op.drop_index("idx_paper_positions_status", table_name="paper_positions")
    op.drop_table("paper_positions")
    op.drop_table("paper_accounts")

    with op.batch_alter_table("portfolio_snapshots", recreate="always") as batch_op:
        batch_op.alter_column(
            "daily_drawdown_pct",
            existing_type=sa.Numeric(precision=20, scale=8),
            type_=sa.Numeric(precision=8, scale=6),
            existing_nullable=False,
        )

    op.execute(sa.text("DELETE FROM orders WHERE signal_id IS NULL"))
    with op.batch_alter_table("orders", recreate="always") as batch_op:
        batch_op.drop_constraint("uq_orders_signal_id", type_="unique")
        batch_op.drop_constraint("ck_orders_trigger_source", type_="check")
        batch_op.drop_constraint("ck_orders_fee", type_="check")
        batch_op.drop_column("trigger_source")
        batch_op.alter_column(
            "signal_id",
            existing_type=sa.String(length=36),
            nullable=False,
        )
        batch_op.alter_column(
            "fee",
            new_column_name="fee_amount",
            existing_type=sa.Numeric(precision=20, scale=8),
            existing_nullable=False,
        )
        batch_op.create_check_constraint("ck_orders_fee_amount", "fee_amount >= 0")

    op.drop_index("idx_signals_status_created_at", table_name="signals")
    with op.batch_alter_table("signals", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_signals_status", type_="check")
        batch_op.drop_constraint("ck_signals_take_profit_pct", type_="check")
        batch_op.drop_constraint("ck_signals_stop_loss_pct", type_="check")
        batch_op.drop_column("decided_at")
        batch_op.drop_column("expires_at")
        batch_op.drop_column("rejection_reason")
        batch_op.drop_column("status")
        batch_op.drop_column("take_profit_pct")
        batch_op.drop_column("stop_loss_pct")
        batch_op.drop_column("timeframe")
        batch_op.alter_column(
            "requested_size_pct",
            existing_type=sa.Numeric(precision=20, scale=8),
            type_=sa.Numeric(precision=6, scale=4),
            existing_nullable=True,
        )
        batch_op.alter_column(
            "confidence",
            existing_type=sa.Numeric(precision=20, scale=8),
            type_=sa.Numeric(precision=5, scale=4),
            existing_nullable=False,
        )

    op.execute(
        sa.text(
            "UPDATE bot_config "
            "SET pair_whitelist = :whitelist, "
            "    min_stop_loss_pct = :min_sl, "
            "    max_stop_loss_pct = :max_sl "
            "WHERE updated_by = 'initial_migration'"
        ).bindparams(
            whitelist=json.dumps(["BTC/USDT", "ETH/USDT"]),
            min_sl=Decimal("0.0050"),
            max_sl=Decimal("0.1000"),
        )
    )
    with op.batch_alter_table("bot_config", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_bot_config_signal_ttl_minutes", type_="check")
        batch_op.drop_constraint("ck_bot_config_execution_mode", type_="check")
        batch_op.drop_constraint("ck_bot_config_min_confidence", type_="check")
        batch_op.drop_constraint("ck_bot_config_symbol_cooldown", type_="check")
        batch_op.drop_constraint("ck_bot_config_min_rr_ratio", type_="check")
        batch_op.drop_constraint("ck_bot_config_max_open_positions", type_="check")
        batch_op.drop_column("signal_ttl_minutes")
        batch_op.drop_column("execution_mode")
        batch_op.drop_column("min_confidence")
        batch_op.drop_column("symbol_cooldown_minutes")
        batch_op.drop_column("min_risk_reward_ratio")
        batch_op.drop_column("max_open_positions")
        batch_op.alter_column(
            "max_daily_drawdown_pct",
            existing_type=sa.Numeric(precision=20, scale=8),
            type_=sa.Numeric(precision=6, scale=4),
            existing_nullable=False,
        )
        batch_op.alter_column(
            "max_stop_loss_pct",
            existing_type=sa.Numeric(precision=20, scale=8),
            type_=sa.Numeric(precision=6, scale=4),
            existing_nullable=False,
        )
        batch_op.alter_column(
            "min_stop_loss_pct",
            existing_type=sa.Numeric(precision=20, scale=8),
            type_=sa.Numeric(precision=6, scale=4),
            existing_nullable=False,
        )
        batch_op.alter_column(
            "max_position_size_pct",
            existing_type=sa.Numeric(precision=20, scale=8),
            type_=sa.Numeric(precision=6, scale=4),
            existing_nullable=False,
        )
