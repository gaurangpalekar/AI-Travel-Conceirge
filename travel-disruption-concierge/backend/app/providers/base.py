"""Provider contracts.

Swapping a mock for a real vendor means implementing one of these Protocols and
registering it in `registry.py`. Nothing above this layer knows the difference.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Protocol, runtime_checkable

from app.core.offers import FlightOffer


class ProviderError(Exception):
    """Non-retryable provider failure."""

    def __init__(self, message: str, code: str = "PROVIDER_ERROR") -> None:
        super().__init__(message)
        self.code = code


class TransientProviderError(ProviderError):
    """Retryable failure - the orchestrator will retry with the same key."""

    def __init__(self, message: str, code: str = "TRANSIENT") -> None:
        super().__init__(message, code)


@dataclass
class SearchRequest:
    origin: str
    destination: str
    earliest_departure: datetime
    latest_arrival: datetime
    cabin: str = "ECONOMY"
    passengers: int = 1
    max_results: int = 20
    exclude_flight_numbers: tuple[str, ...] = ()
    reference_departure: datetime | None = None
    reference_arrival: datetime | None = None


@dataclass
class RevalidationResult:
    offer_id: str
    available: bool
    price: float
    currency: str
    seats_available: int
    price_changed_pct: float = 0.0
    reason: str = ""
    checked_at: str = ""


@dataclass
class BookingResult:
    offer_id: str
    status: str  # CONFIRMED | FAILED
    provider_ref: str = ""
    price: float = 0.0
    currency: str = "INR"
    pnr: str = ""
    error: str = ""
    idempotent_replay: bool = False


@dataclass
class HotelBookingView:
    provider_ref: str
    hotel_name: str
    city: str
    check_in: date
    check_out: date
    expected_arrival: datetime
    status: str


@dataclass
class HotelUpdateResult:
    provider_ref: str
    status: str  # UPDATED | FAILED
    new_check_in: date | None = None
    new_expected_arrival: datetime | None = None
    note: str = ""
    error: str = ""
    idempotent_replay: bool = False


@dataclass
class NotificationResult:
    channel: str
    status: str  # SENT | FAILED
    recipient: str = ""
    provider_ref: str = ""
    error: str = ""
    meta: dict = field(default_factory=dict)


@runtime_checkable
class FlightProvider(Protocol):
    name: str

    def search(self, request: SearchRequest) -> list[FlightOffer]: ...

    def revalidate(self, offer_id: str, *, attempt_rank: int = 0) -> RevalidationResult: ...

    def book(
        self,
        offer_id: str,
        *,
        passenger: dict,
        idempotency_key: str,
        attempt_rank: int = 0,
    ) -> BookingResult: ...


@runtime_checkable
class HotelProvider(Protocol):
    name: str

    def get_booking(self, provider_ref: str) -> HotelBookingView: ...

    def update_arrival(
        self,
        provider_ref: str,
        *,
        new_check_in: date,
        new_expected_arrival: datetime,
        note: str,
        idempotency_key: str,
    ) -> HotelUpdateResult: ...


@runtime_checkable
class NotificationProvider(Protocol):
    name: str

    def send(
        self,
        *,
        channel: str,
        recipient: str,
        subject: str,
        body: str,
        idempotency_key: str,
    ) -> NotificationResult: ...
