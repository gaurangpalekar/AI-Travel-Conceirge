from __future__ import annotations

from datetime import date, datetime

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
    offer_id: str | None = None


class TravellerUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    email: str | None = Field(default=None, min_length=3, max_length=180)
    phone: str | None = Field(default=None, max_length=40)


class ChatSessionRequest(BaseModel):
    trip_code: str


class ChatMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


class ChatOfferSelectionRequest(BaseModel):
    offer_id: str = Field(min_length=1, max_length=64)


class ExternalFlightSearchRequest(BaseModel):
    origin: str
    destination: str
    departure_date: date
    return_date: date | None = None
    adults: int = Field(default=1, ge=1, le=9)
    currency: str = Field(default="INR", min_length=3, max_length=3)


class ExternalHotelSearchRequest(BaseModel):
    destination_id: str
    check_in: date
    check_out: date
    adults: int = Field(default=1, ge=1, le=20)
    rooms: int = Field(default=1, ge=1, le=10)
    currency: str = Field(default="INR", min_length=3, max_length=3)
