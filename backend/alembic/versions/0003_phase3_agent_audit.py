"""Phase 3 agent audit table (agent_runs) and signals.reference_price.

Revision ID: 0003_phase3_agent_audit
Revises: 0002_phase2_spec_alignment
Create Date: 2026-12-08 02:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0003_phase3_agent_audit"
down_revision: Union[str, None] = "0002_phase2_spec_alignment"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("signals", recreate="always") as batch_op:
        batch_op.add_column(
            sa.Column(
                "reference_price",
                sa.Numeric(precision=20, scale=8),
                nullable=True,
            )
        )
        batch_op.create_check_constraint(
            "ck_signals_reference_price",
            "reference_price IS NULL OR reference_price > 0",
        )

    op.create_table(
        "agent_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("timeframe", sa.String(length=16), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("model_name", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("input_context_json", sa.JSON(), nullable=False),
        sa.Column("raw_output_text", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("signal_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('SUCCESS', 'VALIDATION_ERROR', 'PROVIDER_ERROR', 'SKIPPED')",
            name="ck_agent_runs_status",
        ),
        sa.CheckConstraint("latency_ms >= 0", name="ck_agent_runs_latency_ms"),
        sa.ForeignKeyConstraint(["signal_id"], ["signals.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_agent_runs_created_at", "agent_runs", ["created_at"], unique=False
    )
    op.create_index(
        "idx_agent_runs_symbol_created_at",
        "agent_runs",
        ["symbol", "created_at"],
        unique=False,
    )
    op.create_index(
        "idx_agent_runs_status_created_at",
        "agent_runs",
        ["status", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("idx_agent_runs_status_created_at", table_name="agent_runs")
    op.drop_index("idx_agent_runs_symbol_created_at", table_name="agent_runs")
    op.drop_index("idx_agent_runs_created_at", table_name="agent_runs")
    op.drop_table("agent_runs")

    with op.batch_alter_table("signals", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_signals_reference_price", type_="check")
        batch_op.drop_column("reference_price")
