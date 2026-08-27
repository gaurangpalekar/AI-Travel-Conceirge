"""add persistent scenario execution history

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "scenario_executions",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("scenario_key", sa.String(64), nullable=False),
        sa.Column("scenario_title", sa.String(180), nullable=False, server_default=""),
        sa.Column("trip_code", sa.String(32), nullable=False),
        sa.Column("run_id", sa.String(32), nullable=True),
        sa.Column("disruption_event_id", sa.String(32), nullable=True),
        sa.Column("triggered_by", sa.String(32), nullable=False, server_default="staff"),
        sa.Column("duplicate_replayed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("request_data", sa.JSON(), nullable=False),
        sa.Column("result_data", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_scenario_executions_scenario_key", "scenario_executions", ["scenario_key"])
    op.create_index("ix_scenario_executions_trip_code", "scenario_executions", ["trip_code"])
    op.create_index("ix_scenario_executions_run_id", "scenario_executions", ["run_id"])
    op.create_index("ix_scenario_executions_created_at", "scenario_executions", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_scenario_executions_created_at", table_name="scenario_executions")
    op.drop_index("ix_scenario_executions_run_id", table_name="scenario_executions")
    op.drop_index("ix_scenario_executions_trip_code", table_name="scenario_executions")
    op.drop_index("ix_scenario_executions_scenario_key", table_name="scenario_executions")
    op.drop_table("scenario_executions")
