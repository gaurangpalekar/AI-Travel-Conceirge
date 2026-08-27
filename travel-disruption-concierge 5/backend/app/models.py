from __future__ import annotations

import enum
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def uid() -> str:
    return uuid.uuid4().hex


def utcnow() -> datetime:
    return datetime.now(tz=timezone.utc)


class FlightStatus(str, enum.Enum):
    SCHEDULED = "SCHEDULED"
    DELAYED = "DELAYED"
    CANCELLED = "CANCELLED"
    DEPARTED = "DEPARTED"
    LANDED = "LANDED"
    MISSED = "MISSED"
    REBOOKED = "REBOOKED"


class TripStatus(str, enum.Enum):
    ON_TRACK = "ON_TRACK"
    AT_RISK = "AT_RISK"
    DISRUPTED = "DISRUPTED"
    RECOVERED = "RECOVERED"
    NEEDS_ATTENTION = "NEEDS_ATTENTION"


class DisruptionType(str, enum.Enum):
    CANCELLATION = "CANCELLATION"
    MAJOR_DELAY = "MAJOR_DELAY"
    MISSED_CONNECTION = "MISSED_CONNECTION"


class RunState(str, enum.Enum):
    DETECTED = "DETECTED"
    SEARCHING = "SEARCHING"
    FILTERING = "FILTERING"
    RANKING = "RANKING"
    REVALIDATING = "REVALIDATING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    BOOKING = "BOOKING"
    BOOKED = "BOOKED"
    UPDATING_HOTEL = "UPDATING_HOTEL"
    NOTIFYING = "NOTIFYING"
    COMPLETED = "COMPLETED"
    PARTIAL_SUCCESS = "PARTIAL_SUCCESS"
    FAILED_NO_OPTIONS = "FAILED_NO_OPTIONS"
    FAILED = "FAILED"


class StepStatus(str, enum.Enum):
    RUNNING = "RUNNING"
    OK = "OK"
    WARN = "WARN"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class Traveller(Base):
    __tablename__ = "travellers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(180))
    phone: Mapped[str] = mapped_column(String(40), default="")
    loyalty_tier: Mapped[str] = mapped_column(String(24), default="GOLD")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    trips: Mapped[list["Trip"]] = relationship(back_populates="traveller")


class Trip(Base):
    __tablename__ = "trips"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    traveller_id: Mapped[str] = mapped_column(ForeignKey("travellers.id"))
    origin: Mapped[str] = mapped_column(String(4))
    destination: Mapped[str] = mapped_column(String(4))
    purpose: Mapped[str] = mapped_column(String(80), default="Business")
    status: Mapped[str] = mapped_column(String(24), default=TripStatus.ON_TRACK.value)
    record_locator: Mapped[str] = mapped_column(String(12), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    traveller: Mapped[Traveller] = relationship(back_populates="trips")
    flights: Mapped[list["Flight"]] = relationship(
        back_populates="trip", order_by="Flight.sequence", cascade="all, delete-orphan"
    )
    hotels: Mapped[list["HotelBooking"]] = relationship(
        back_populates="trip", cascade="all, delete-orphan"
    )
    policy: Mapped["Policy"] = relationship(
        back_populates="trip", uselist=False, cascade="all, delete-orphan"
    )


class Flight(Base):
    __tablename__ = "flights"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    trip_id: Mapped[str] = mapped_column(ForeignKey("trips.id"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    carrier: Mapped[str] = mapped_column(String(3))
    flight_number: Mapped[str] = mapped_column(String(10))
    origin: Mapped[str] = mapped_column(String(4))
    destination: Mapped[str] = mapped_column(String(4))
    origin_terminal: Mapped[str] = mapped_column(String(6), default="")
    destination_terminal: Mapped[str] = mapped_column(String(6), default="")
    origin_tz: Mapped[str] = mapped_column(String(48), default="UTC")
    destination_tz: Mapped[str] = mapped_column(String(48), default="UTC")
    scheduled_departure: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    scheduled_arrival: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    estimated_departure: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    estimated_arrival: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default=FlightStatus.SCHEDULED.value)
    cabin: Mapped[str] = mapped_column(String(16), default="ECONOMY")
    fare_amount: Mapped[float] = mapped_column(Float, default=0.0)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    pnr: Mapped[str] = mapped_column(String(12), default="")
    is_replacement: Mapped[bool] = mapped_column(Boolean, default=False)
    replaces_flight_id: Mapped[str | None] = mapped_column(String(32), nullable=True)

    trip: Mapped[Trip] = relationship(back_populates="flights")

    @property
    def delay_minutes(self) -> int:
        # SQLite drops timezone metadata when round-tripping datetimes while
        # provider events are timezone-aware. Normalise both before arithmetic.
        from app.core.timing import as_utc

        return int(
            (as_utc(self.estimated_arrival) - as_utc(self.scheduled_arrival)).total_seconds() // 60
        )


class HotelBooking(Base):
    __tablename__ = "hotel_bookings"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    trip_id: Mapped[str] = mapped_column(ForeignKey("trips.id"), index=True)
    provider_ref: Mapped[str] = mapped_column(String(40), unique=True)
    hotel_name: Mapped[str] = mapped_column(String(160))
    city: Mapped[str] = mapped_column(String(80))
    check_in: Mapped[date] = mapped_column(Date)
    check_out: Mapped[date] = mapped_column(Date)
    expected_arrival: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    rate_amount: Mapped[float] = mapped_column(Float, default=0.0)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    status: Mapped[str] = mapped_column(String(24), default="CONFIRMED")
    last_note: Mapped[str] = mapped_column(Text, default="")

    trip: Mapped[Trip] = relationship(back_populates="hotels")


class Policy(Base):
    __tablename__ = "policies"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    trip_id: Mapped[str] = mapped_column(ForeignKey("trips.id"), unique=True)

    # Hard filters
    max_price: Mapped[float] = mapped_column(Float, default=85000)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    min_cabin: Mapped[str] = mapped_column(String(16), default="ECONOMY")
    preferred_airlines: Mapped[list] = mapped_column(JSON, default=list)
    blocked_airlines: Mapped[list] = mapped_column(JSON, default=list)
    max_stops: Mapped[int] = mapped_column(Integer, default=1)
    max_arrival_delay_minutes: Mapped[int] = mapped_column(Integer, default=720)
    allow_airport_change: Mapped[bool] = mapped_column(Boolean, default=False)
    allow_overnight_layover: Mapped[bool] = mapped_column(Boolean, default=False)
    min_layover_minutes: Mapped[int] = mapped_column(Integer, default=60)

    # Connection maths
    minimum_connection_minutes: Mapped[int] = mapped_column(Integer, default=60)
    safety_buffer_minutes: Mapped[int] = mapped_column(Integer, default=10)

    # Automation limits
    auto_rebook_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    require_traveller_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    auto_rebook_max_price: Mapped[float] = mapped_column(Float, default=75000)
    auto_hotel_update_enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    # Ranking weights (must be tuned deterministically, not by the model)
    weight_cost: Mapped[float] = mapped_column(Float, default=0.35)
    weight_arrival: Mapped[float] = mapped_column(Float, default=0.30)
    weight_stops: Mapped[float] = mapped_column(Float, default=0.15)
    weight_airline: Mapped[float] = mapped_column(Float, default=0.10)
    weight_risk: Mapped[float] = mapped_column(Float, default=0.10)

    trip: Mapped[Trip] = relationship(back_populates="policy")


class DisruptionEvent(Base):
    __tablename__ = "disruption_events"
    __table_args__ = (UniqueConstraint("event_key", name="uq_disruption_event_key"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    trip_id: Mapped[str] = mapped_column(ForeignKey("trips.id"), index=True)
    flight_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    event_key: Mapped[str] = mapped_column(String(160), index=True)
    type: Mapped[str] = mapped_column(String(32))
    severity: Mapped[str] = mapped_column(String(16), default="HIGH")
    source: Mapped[str] = mapped_column(String(32), default="mock-feed")
    headline: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)


class RecoveryRun(Base):
    __tablename__ = "recovery_runs"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_run_idempotency"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    trip_id: Mapped[str] = mapped_column(ForeignKey("trips.id"), index=True)
    disruption_event_id: Mapped[str] = mapped_column(String(32), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(160))
    state: Mapped[str] = mapped_column(String(32), default=RunState.DETECTED.value)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    selected_offer_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    offers_seen: Mapped[int] = mapped_column(Integer, default=0)
    offers_valid: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    hotel_updated: Mapped[bool] = mapped_column(Boolean, default=False)
    notified: Mapped[bool] = mapped_column(Boolean, default=False)
    failure_reason: Mapped[str] = mapped_column(Text, default="")
    manual_actions: Mapped[list] = mapped_column(JSON, default=list)
    explanation: Mapped[str] = mapped_column(Text, default="")
    correlation_id: Mapped[str] = mapped_column(String(32), default=uid)

    steps: Mapped[list["RecoveryStep"]] = relationship(
        back_populates="run", order_by="RecoveryStep.sequence", cascade="all, delete-orphan"
    )
    offers: Mapped[list["OfferRecord"]] = relationship(
        back_populates="run", order_by="OfferRecord.rank", cascade="all, delete-orphan"
    )
    agent_runs: Mapped[list["AgentRun"]] = relationship(
        back_populates="run", order_by="AgentRun.created_at", cascade="all, delete-orphan"
    )


class RecoveryStep(Base):
    __tablename__ = "recovery_steps"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    run_id: Mapped[str] = mapped_column(ForeignKey("recovery_runs.id"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    key: Mapped[str] = mapped_column(String(48))
    title: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(16), default=StepStatus.RUNNING.value)
    message: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    run: Mapped[RecoveryRun] = relationship(back_populates="steps")


class OfferRecord(Base):
    __tablename__ = "offer_records"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    run_id: Mapped[str] = mapped_column(ForeignKey("recovery_runs.id"), index=True)
    offer_id: Mapped[str] = mapped_column(String(64))
    rank: Mapped[int] = mapped_column(Integer, default=9999)
    score: Mapped[float] = mapped_column(Float, default=0.0)
    valid: Mapped[bool] = mapped_column(Boolean, default=False)
    rejections: Mapped[list] = mapped_column(JSON, default=list)
    breakdown: Mapped[dict] = mapped_column(JSON, default=dict)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    outcome: Mapped[str] = mapped_column(String(32), default="EVALUATED")

    run: Mapped[RecoveryRun] = relationship(back_populates="offers")


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    run_id: Mapped[str] = mapped_column(ForeignKey("recovery_runs.id"), index=True)
    task: Mapped[str] = mapped_column(String(32))
    provider: Mapped[str] = mapped_column(String(24))
    model: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(16), default="COMPLETED")
    used_fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    input_data: Mapped[dict] = mapped_column(JSON, default=dict)
    output_data: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    run: Mapped[RecoveryRun] = relationship(back_populates="agent_runs")


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    trip_id: Mapped[str] = mapped_column(ForeignKey("trips.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    booking_state: Mapped[str] = mapped_column(String(32), default="IDLE")
    booking_requirements: Mapped[dict] = mapped_column(JSON, default=dict)
    booking_options: Mapped[list] = mapped_column(JSON, default=list)
    selected_booking_offer_id: Mapped[str] = mapped_column(String(64), default="")
    booking_result: Mapped[dict] = mapped_column(JSON, default=dict)

    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="session", order_by="ChatMessage.created_at", cascade="all, delete-orphan"
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    session_id: Mapped[str] = mapped_column(ForeignKey("chat_sessions.id"), index=True)
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(String(24), default="")
    model: Mapped[str] = mapped_column(String(80), default="")
    used_fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    tool_name: Mapped[str] = mapped_column(String(64), default="")
    tool_result: Mapped[dict] = mapped_column(JSON, default=dict)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    suggested_actions: Mapped[list] = mapped_column(JSON, default=list)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    session: Mapped[ChatSession] = relationship(back_populates="messages")


class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_booking_idempotency"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    run_id: Mapped[str] = mapped_column(String(32), index=True)
    trip_id: Mapped[str] = mapped_column(String(32), index=True)
    offer_id: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(24), default="PENDING")
    provider_ref: Mapped[str] = mapped_column(String(40), default="")
    price: Mapped[float] = mapped_column(Float, default=0.0)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    trip_id: Mapped[str] = mapped_column(String(32), index=True)
    run_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    channel: Mapped[str] = mapped_column(String(16), default="email")
    recipient: Mapped[str] = mapped_column(String(180), default="")
    subject: Mapped[str] = mapped_column(String(200), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="SENT")
    generated_by: Mapped[str] = mapped_column(String(24), default="template")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_trip_ts", "trip_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    trip_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    run_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    correlation_id: Mapped[str] = mapped_column(String(32), default="")
    actor: Mapped[str] = mapped_column(String(32), default="system")
    action: Mapped[str] = mapped_column(String(64))
    entity_type: Mapped[str] = mapped_column(String(32), default="")
    entity_id: Mapped[str] = mapped_column(String(64), default="")
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(String(180), primary_key=True)
    scope: Mapped[str] = mapped_column(String(48), default="")
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DemoConfig(Base):
    """Single-row table that scripts failure injection for the demo."""

    __tablename__ = "demo_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    fail_revalidation_ranks: Mapped[list] = mapped_column(JSON, default=lambda: [1])
    fail_booking_ranks: Mapped[list] = mapped_column(JSON, default=list)
    hotel_update_fails: Mapped[bool] = mapped_column(Boolean, default=False)
    notification_fails: Mapped[bool] = mapped_column(Boolean, default=False)
    force_no_alternatives: Mapped[bool] = mapped_column(Boolean, default=False)
    latency_multiplier: Mapped[float] = mapped_column(Float, default=1.0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ScenarioExecution(Base):
    """Persistent record of every demo scenario trigger, surviving demo resets."""

    __tablename__ = "scenario_executions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    scenario_key: Mapped[str] = mapped_column(String(64), index=True)
    scenario_title: Mapped[str] = mapped_column(String(180), default="")
    trip_code: Mapped[str] = mapped_column(String(32), index=True)
    run_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    disruption_event_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    triggered_by: Mapped[str] = mapped_column(String(32), default="staff")
    duplicate_replayed: Mapped[bool] = mapped_column(Boolean, default=False)
    request_data: Mapped[dict] = mapped_column(JSON, default=dict)
    result_data: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class ExternalApiCall(Base):
    __tablename__ = "external_api_calls"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    provider: Mapped[str] = mapped_column(String(32), index=True)
    operation: Mapped[str] = mapped_column(String(64), index=True)
    trip_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    status_code: Mapped[int] = mapped_column(Integer, default=200)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    request_meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class ExternalDataSnapshot(Base):
    __tablename__ = "external_data_snapshots"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    provider: Mapped[str] = mapped_column(String(32), index=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    trip_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    external_id: Mapped[str] = mapped_column(String(160), default="", index=True)
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    normalized: Mapped[dict] = mapped_column(JSON, default=dict)
    raw: Mapped[dict] = mapped_column(JSON, default=dict)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
