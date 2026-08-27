"""add conversational trip booking state

Revision ID: 0006
Revises: 0005
"""

from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chat_sessions", sa.Column("booking_state", sa.String(32), nullable=False, server_default="IDLE"))
    op.add_column("chat_sessions", sa.Column("booking_requirements", sa.JSON(), nullable=False, server_default="{}"))
    op.add_column("chat_sessions", sa.Column("booking_options", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("chat_sessions", sa.Column("selected_booking_offer_id", sa.String(64), nullable=False, server_default=""))
    op.add_column("chat_sessions", sa.Column("booking_result", sa.JSON(), nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("chat_sessions", "booking_result")
    op.drop_column("chat_sessions", "selected_booking_offer_id")
    op.drop_column("chat_sessions", "booking_options")
    op.drop_column("chat_sessions", "booking_requirements")
    op.drop_column("chat_sessions", "booking_state")
