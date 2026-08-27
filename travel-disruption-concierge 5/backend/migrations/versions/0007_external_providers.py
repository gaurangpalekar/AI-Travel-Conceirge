"""add external provider observations and usage"""
from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "external_api_calls",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("trip_id", sa.String(32)),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("error", sa.Text(), nullable=False),
        sa.Column("request_meta", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_external_api_calls_provider", "external_api_calls", ["provider"])
    op.create_index("ix_external_api_calls_operation", "external_api_calls", ["operation"])
    op.create_index("ix_external_api_calls_trip_id", "external_api_calls", ["trip_id"])
    op.create_index("ix_external_api_calls_created_at", "external_api_calls", ["created_at"])
    op.create_table(
        "external_data_snapshots",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("trip_id", sa.String(32)),
        sa.Column("external_id", sa.String(160), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("normalized", sa.JSON(), nullable=False),
        sa.Column("raw", sa.JSON(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    for column in ("provider", "kind", "trip_id", "external_id", "fingerprint", "created_at"):
        op.create_index(f"ix_external_data_snapshots_{column}", "external_data_snapshots", [column])


def downgrade() -> None:
    op.drop_table("external_data_snapshots")
    op.drop_table("external_api_calls")
