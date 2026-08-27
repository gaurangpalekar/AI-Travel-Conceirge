from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class FlightStatusEvent(BaseModel):
    """Payload from an airline status feed."""

    trip_code: str
    flight_number: str = Field(description="Carrier + number, e.g. AI2984")
    status: str | None = Field(default=None, description="SCHEDULED|DELAYED|CANCELLED|DEPARTED|LANDED")
    estimated_departure: datetime | None = None
    estimated_arrival: datetime | None = None
    source: str = "mock-feed"
    event_id: str | None = Field(
        default=None,
        description="Optional feed-supplied id; identical ids are treated as duplicates.",
    )


class PolicyUpdate(BaseModel):
    max_price: float | None = None
    min_cabin: str | None = None
    preferred_airlines: list[str] | None = None
    blocked_airlines: list[str] | None = None
    max_stops: int | None = None
    max_arrival_delay_minutes: int | None = None
    allow_airport_change: bool | None = None
    allow_overnight_layover: bool | None = None
    min_layover_minutes: int | None = None
    minimum_connection_minutes: int | None = None
    safety_buffer_minutes: int | None = None
    auto_rebook_enabled: bool | None = None
    require_traveller_consent: bool | None = None
    auto_rebook_max_price: float | None = None
    auto_hotel_update_enabled: bool | None = None
    weight_cost: float | None = None
    weight_arrival: float | None = None
    weight_stops: float | None = None
    weight_airline: float | None = None
    weight_risk: float | None = None


class DemoConfigUpdate(BaseModel):
    fail_revalidation_ranks: list[int] | None = None
    fail_booking_ranks: list[int] | None = None
    hotel_update_fails: bool | None = None
    notification_fails: bool | None = None
    force_no_alternatives: bool | None = None
    latency_multiplier: float | None = None


class ScenarioRequest(BaseModel):
    trip_code: str = "TRIP-BOM-LHR-001"
    replay_duplicate: bool = Field(
        default=False, description="Send the same event twice to prove de-duplication."
    )


class ApprovalRequest(BaseModel):
    approved_by: str = "ops-desk"
    note: str = ""


class TravellerUpdate(BaseModel):
    """Editable personal details. Loyalty tier is issued by the airline, not set here."""

    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
