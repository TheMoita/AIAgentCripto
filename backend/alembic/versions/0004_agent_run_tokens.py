"""Add LLM token usage telemetry columns to agent_runs.

Revision ID: 0004_agent_run_tokens
Revises: 0003_phase3_agent_audit
Create Date: 2026-12-14 15:40:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0004_agent_run_tokens"
down_revision: Union[str, None] = "0003_phase3_agent_audit"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("agent_runs", recreate="auto") as batch_op:
        batch_op.add_column(sa.Column("prompt_tokens", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("output_tokens", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("thoughts_tokens", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("total_tokens", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("agent_runs", recreate="always") as batch_op:
        batch_op.drop_column("total_tokens")
        batch_op.drop_column("thoughts_tokens")
        batch_op.drop_column("output_tokens")
        batch_op.drop_column("prompt_tokens")
