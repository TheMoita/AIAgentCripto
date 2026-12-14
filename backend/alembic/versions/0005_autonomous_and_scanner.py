"""Add autonomous/scanner configuration columns to bot_config.

Revision ID: 0005_autonomous_and_scanner
Revises: 0004_agent_run_tokens
Create Date: 2026-12-14 16:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0005_autonomous_and_scanner"
down_revision: Union[str, None] = "0004_agent_run_tokens"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("bot_config", recreate="always") as batch_op:
        batch_op.add_column(
            sa.Column(
                "sl_cooldown_hours",
                sa.Integer(),
                nullable=False,
                server_default="8",
            )
        )
        batch_op.add_column(
            sa.Column(
                "universe_mode",
                sa.String(length=24),
                nullable=False,
                server_default="WHITELIST",
            )
        )
        batch_op.add_column(
            sa.Column(
                "scanner_max_candidates",
                sa.Integer(),
                nullable=False,
                server_default="4",
            )
        )
        batch_op.add_column(
            sa.Column(
                "scanner_min_volume_usdt",
                sa.Numeric(precision=20, scale=8),
                nullable=False,
                server_default="50000000.00000000",
            )
        )
        batch_op.create_check_constraint(
            "ck_bot_config_sl_cooldown_hours", "sl_cooldown_hours >= 0"
        )
        batch_op.create_check_constraint(
            "ck_bot_config_universe_mode",
            "universe_mode IN ('WHITELIST', 'DYNAMIC_SCANNER')",
        )
        batch_op.create_check_constraint(
            "ck_bot_config_scanner_max_candidates",
            "scanner_max_candidates >= 1 AND scanner_max_candidates <= 20",
        )
        batch_op.create_check_constraint(
            "ck_bot_config_scanner_min_volume_usdt",
            "scanner_min_volume_usdt > 0",
        )


def downgrade() -> None:
    with op.batch_alter_table("bot_config", recreate="always") as batch_op:
        batch_op.drop_constraint(
            "ck_bot_config_scanner_min_volume_usdt", type_="check"
        )
        batch_op.drop_constraint(
            "ck_bot_config_scanner_max_candidates", type_="check"
        )
        batch_op.drop_constraint("ck_bot_config_universe_mode", type_="check")
        batch_op.drop_constraint("ck_bot_config_sl_cooldown_hours", type_="check")
        batch_op.drop_column("scanner_min_volume_usdt")
        batch_op.drop_column("scanner_max_candidates")
        batch_op.drop_column("universe_mode")
        batch_op.drop_column("sl_cooldown_hours")
