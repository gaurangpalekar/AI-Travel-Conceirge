"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-01-01 00:00:00
"""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "travellers",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(180), nullable=False),
        sa.Column("phone", sa.String(40), nullable=False, server_default=""),
        sa.Column("loyalty_tier", sa.String(24), nullable=False, server_default="GOLD"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "trips",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("code", sa.String(32), nullable=False, unique=True),
        sa.Column("traveller_id", sa.String(32), sa.ForeignKey("travellers.id"), nullable=False),
        sa.Column("origin", sa.String(4), nullable=False),
        sa.Column("destination", sa.String(4), nullable=False),
        sa.Column("purpose", sa.String(80), nullable=False, server_default="Business"),
        sa.Column("status", sa.String(24), nullable=False, server_default="ON_TRACK"),
        sa.Column("record_locator", sa.String(12), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_trips_code", "trips", ["code"])

    op.create_table(
        "flights",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("trip_id", sa.String(32), sa.ForeignKey("trips.id"), nullable=False),
        sa.Column("sequence", sa.Integer, nullable=False),
        sa.Column("carrier", sa.String(3), nullable=False),
        sa.Column("flight_number", sa.String(10), nullable=False),
        sa.Column("origin", sa.String(4), nullable=False),
        sa.Column("destination", sa.String(4), nullable=False),
        sa.Column("origin_terminal", sa.String(6), nullable=False, server_default=""),
        sa.Column("destination_terminal", sa.String(6), nullable=False, server_default=""),
        sa.Column("origin_tz", sa.String(48), nullable=False, server_default="UTC"),
        sa.Column("destination_tz", sa.String(48), nullable=False, server_default="UTC"),
        sa.Column("scheduled_departure", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scheduled_arrival", sa.DateTime(timezone=True), nullable=False),
        sa.Column("estimated_departure", sa.DateTime(timezone=True), nullable=False),
        sa.Column("estimated_arrival", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="SCHEDULED"),
        sa.Column("cabin", sa.String(16), nullable=False, server_default="ECONOMY"),
        sa.Column("fare_amount", sa.Float, nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("pnr", sa.String(12), nullable=False, server_default=""),
        sa.Column("is_replacement", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("replaces_flight_id", sa.String(32), nullable=True),
    )
    op.create_index("ix_flights_trip_id", "flights", ["trip_id"])

    op.create_table(
        "hotel_bookings",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("trip_id", sa.String(32), sa.ForeignKey("trips.id"), nullable=False),
        sa.Column("provider_ref", sa.String(40), nullable=False, unique=True),
        sa.Column("hotel_name", sa.String(160), nullable=False),
        sa.Column("city", sa.String(80), nullable=False),
        sa.Column("check_in", sa.Date, nullable=False),
        sa.Column("check_out", sa.Date, nullable=False),
        sa.Column("expected_arrival", sa.DateTime(timezone=True), nullable=False),
        sa.Column("rate_amount", sa.Float, nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("status", sa.String(24), nullable=False, server_default="CONFIRMED"),
        sa.Column("last_note", sa.Text, nullable=False, server_default=""),
    )
    op.create_index("ix_hotel_bookings_trip_id", "hotel_bookings", ["trip_id"])

    op.create_table(
        "policies",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("trip_id", sa.String(32), sa.ForeignKey("trips.id"), nullable=False, unique=True),
        sa.Column("max_price", sa.Float, nullable=False, server_default="85000"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("min_cabin", sa.String(16), nullable=False, server_default="ECONOMY"),
        sa.Column("preferred_airlines", sa.JSON, nullable=False),
        sa.Column("blocked_airlines", sa.JSON, nullable=False),
        sa.Column("max_stops", sa.Integer, nullable=False, server_default="1"),
        sa.Column("max_arrival_delay_minutes", sa.Integer, nullable=False, server_default="720"),
        sa.Column("allow_airport_change", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("allow_overnight_layover", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("min_layover_minutes", sa.Integer, nullable=False, server_default="60"),
        sa.Column("minimum_connection_minutes", sa.Integer, nullable=False, server_default="60"),
        sa.Column("safety_buffer_minutes", sa.Integer, nullable=False, server_default="10"),
        sa.Column("auto_rebook_enabled", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("auto_rebook_max_price", sa.Float, nullable=False, server_default="75000"),
        sa.Column("auto_hotel_update_enabled", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("weight_cost", sa.Float, nullable=False, server_default="0.35"),
        sa.Column("weight_arrival", sa.Float, nullable=False, server_default="0.30"),
        sa.Column("weight_stops", sa.Float, nullable=False, server_default="0.15"),
        sa.Column("weight_airline", sa.Float, nullable=False, server_default="0.10"),
        sa.Column("weight_risk", sa.Float, nullable=False, server_default="0.10"),
    )

    op.create_table(
        "disruption_events",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("trip_id", sa.String(32), sa.ForeignKey("trips.id"), nullable=False),
        sa.Column("flight_id", sa.String(32), nullable=True),
        sa.Column("event_key", sa.String(160), nullable=False),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False, server_default="HIGH"),
        sa.Column("source", sa.String(32), nullable=False, server_default="mock-feed"),
        sa.Column("headline", sa.Text, nullable=False, server_default=""),
        sa.Column("detail", sa.JSON, nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("acknowledged", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("event_key", name="uq_disruption_event_key"),
    )
    op.create_index("ix_disruption_events_trip_id", "disruption_events", ["trip_id"])
    op.create_index("ix_disruption_events_event_key", "disruption_events", ["event_key"])

    op.create_table(
        "recovery_runs",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("trip_id", sa.String(32), sa.ForeignKey("trips.id"), nullable=False),
        sa.Column("disruption_event_id", sa.String(32), nullable=False),
        sa.Column("idempotency_key", sa.String(160), nullable=False),
        sa.Column("state", sa.String(32), nullable=False, server_default="DETECTED"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("selected_offer_id", sa.String(64), nullable=True),
        sa.Column("offers_seen", sa.Integer, nullable=False, server_default="0"),
        sa.Column("offers_valid", sa.Integer, nullable=False, server_default="0"),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("hotel_updated", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("notified", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("failure_reason", sa.Text, nullable=False, server_default=""),
        sa.Column("manual_actions", sa.JSON, nullable=False),
        sa.Column("explanation", sa.Text, nullable=False, server_default=""),
        sa.Column("correlation_id", sa.String(32), nullable=False, server_default=""),
        sa.UniqueConstraint("idempotency_key", name="uq_run_idempotency"),
    )
    op.create_index("ix_recovery_runs_trip_id", "recovery_runs", ["trip_id"])
    op.create_index("ix_recovery_runs_event", "recovery_runs", ["disruption_event_id"])

    op.create_table(
        "recovery_steps",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("run_id", sa.String(32), sa.ForeignKey("recovery_runs.id"), nullable=False),
        sa.Column("sequence", sa.Integer, nullable=False),
        sa.Column("key", sa.String(48), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="RUNNING"),
        sa.Column("message", sa.Text, nullable=False, server_default=""),
        sa.Column("detail", sa.JSON, nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_recovery_steps_run_id", "recovery_steps", ["run_id"])

    op.create_table(
        "offer_records",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("run_id", sa.String(32), sa.ForeignKey("recovery_runs.id"), nullable=False),
        sa.Column("offer_id", sa.String(64), nullable=False),
        sa.Column("rank", sa.Integer, nullable=False, server_default="9999"),
        sa.Column("score", sa.Float, nullable=False, server_default="0"),
        sa.Column("valid", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("rejections", sa.JSON, nullable=False),
        sa.Column("breakdown", sa.JSON, nullable=False),
        sa.Column("payload", sa.JSON, nullable=False),
        sa.Column("outcome", sa.String(32), nullable=False, server_default="EVALUATED"),
    )
    op.create_index("ix_offer_records_run_id", "offer_records", ["run_id"])

    op.create_table(
        "bookings",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("run_id", sa.String(32), nullable=False),
        sa.Column("trip_id", sa.String(32), nullable=False),
        sa.Column("offer_id", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(160), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="PENDING"),
        sa.Column("provider_ref", sa.String(40), nullable=False, server_default=""),
        sa.Column("price", sa.Float, nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("attempt", sa.Integer, nullable=False, server_default="1"),
        sa.Column("error", sa.Text, nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("idempotency_key", name="uq_booking_idempotency"),
    )
    op.create_index("ix_bookings_run_id", "bookings", ["run_id"])
    op.create_index("ix_bookings_trip_id", "bookings", ["trip_id"])

    op.create_table(
        "notifications",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("trip_id", sa.String(32), nullable=False),
        sa.Column("run_id", sa.String(32), nullable=True),
        sa.Column("channel", sa.String(16), nullable=False, server_default="email"),
        sa.Column("recipient", sa.String(180), nullable=False, server_default=""),
        sa.Column("subject", sa.String(200), nullable=False, server_default=""),
        sa.Column("body", sa.Text, nullable=False, server_default=""),
        sa.Column("status", sa.String(16), nullable=False, server_default="SENT"),
        sa.Column("generated_by", sa.String(24), nullable=False, server_default="template"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_notifications_trip_id", "notifications", ["trip_id"])

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("trip_id", sa.String(32), nullable=True),
        sa.Column("run_id", sa.String(32), nullable=True),
        sa.Column("correlation_id", sa.String(32), nullable=False, server_default=""),
        sa.Column("actor", sa.String(32), nullable=False, server_default="system"),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("entity_type", sa.String(32), nullable=False, server_default=""),
        sa.Column("entity_id", sa.String(64), nullable=False, server_default=""),
        sa.Column("data", sa.JSON, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_trip_ts", "audit_logs", ["trip_id", "created_at"])

    op.create_table(
        "idempotency_keys",
        sa.Column("key", sa.String(180), primary_key=True),
        sa.Column("scope", sa.String(48), nullable=False, server_default=""),
        sa.Column("result", sa.JSON, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "demo_config",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("fail_revalidation_ranks", sa.JSON, nullable=False),
        sa.Column("fail_booking_ranks", sa.JSON, nullable=False),
        sa.Column("hotel_update_fails", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("notification_fails", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("force_no_alternatives", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("latency_multiplier", sa.Float, nullable=False, server_default="1.0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.execute(
        "INSERT INTO demo_config (id, fail_revalidation_ranks, fail_booking_ranks, "
        "hotel_update_fails, notification_fails, force_no_alternatives, latency_multiplier, updated_at) "
        "VALUES (1, '[1]', '[]', false, false, false, 1.0, CURRENT_TIMESTAMP)"
    )


def downgrade() -> None:
    for table in (
        "demo_config",
        "idempotency_keys",
        "audit_logs",
        "notifications",
        "bookings",
        "offer_records",
        "recovery_steps",
        "recovery_runs",
        "disruption_events",
        "policies",
        "hotel_bookings",
        "flights",
        "trips",
        "travellers",
    ):
        op.drop_table(table)
