"""Add pause_new_entries to bot_config and universe_source to paper_positions.

Revision ID: 0006_controls_and_analytics
Revises: 0005_autonomous_and_scanner
Create Date: 2026-12-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0006_controls_and_analytics"
down_revision: Union[str, None] = "0005_autonomous_and_scanner"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "bot_config" in tables:
        bot_cols = {col["name"] for col in inspector.get_columns("bot_config")}
        if "pause_new_entries" not in bot_cols:
            op.add_column(
                "bot_config",
                sa.Column(
                    "pause_new_entries",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                ),
            )

    if "paper_positions" in tables:
        pos_cols = {col["name"] for col in inspector.get_columns("paper_positions")}
        if "universe_source" not in pos_cols:
            op.add_column(
                "paper_positions",
                sa.Column("universe_source", sa.String(length=16), nullable=True),
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "paper_positions" in tables:
        pos_cols = {col["name"] for col in inspector.get_columns("paper_positions")}
        if "universe_source" in pos_cols:
            with op.batch_alter_table("paper_positions") as batch_op:
                batch_op.drop_column("universe_source")

    if "bot_config" in tables:
        bot_cols = {col["name"] for col in inspector.get_columns("bot_config")}
        if "pause_new_entries" in bot_cols:
            with op.batch_alter_table("bot_config") as batch_op:
                batch_op.drop_column("pause_new_entries")
