"""Mock flight provider.

Returns a fixed catalogue of 19 alternatives positioned relative to the
disrupted flight, so the search result is identical on every run. Failures are
scripted (never random) through `FailureScript`, which the demo controls drive.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from app.core.offers import FlightOffer, Segment
from app.core.timing import as_utc
from app.providers.base import (
    BookingResult,
    ProviderError,
    RevalidationResult,
    SearchRequest,
    TransientProviderError,
)


@dataclass
class FailureScript:
    fail_revalidation_ranks: tuple[int, ...] = ()
    fail_booking_ranks: tuple[int, ...] = ()
    force_no_alternatives: bool = False


@dataclass
class _Leg:
    carrier: str
    number: str
    origin: str
    destination: str
    minutes: int
    origin_terminal: str = ""
    destination_terminal: str = ""


@dataclass
class _CatalogueEntry:
    offer_id: str
    departure_offset: int  # minutes after the original outbound departure
    legs: list[_Leg]
    layovers: list[int]
    price: float
    cabin: str
    seats: int
    refundable: bool = False
    origin_override: str | None = None
    tags: list[str] = field(default_factory=list)


def _catalogue() -> list[_CatalogueEntry]:
    return [
        _CatalogueEntry("TDC-AI0111R", 45, [_Leg("AI", "AI111R", "DEL", "LHR", 555, "T3", "T2")], [], 62000, "ECONOMY", 4),
        _CatalogueEntry("TDC-BA0142", 120, [_Leg("BA", "BA142", "DEL", "LHR", 570, "T3", "T5")], [], 71000, "ECONOMY", 6),
        _CatalogueEntry("TDC-VS0301", 180, [_Leg("VS", "VS301", "DEL", "LHR", 580, "T3", "T3")], [], 68500, "ECONOMY", 4),
        _CatalogueEntry("TDC-AI0161", 240, [_Leg("AI", "AI161", "DEL", "LHR", 560, "T3", "T2")], [], 59500, "ECONOMY", 9),
        _CatalogueEntry(
            "TDC-LH0763", 150,
            [_Leg("LH", "LH763", "DEL", "FRA", 480, "T3", "T1"), _Leg("LH", "LH906", "FRA", "LHR", 110, "T1", "T2")],
            [95], 54000, "ECONOMY", 5,
        ),
        _CatalogueEntry(
            "TDC-EK0511", 90,
            [_Leg("EK", "EK511", "DEL", "DXB", 230, "T3", "T3"), _Leg("EK", "EK007", "DXB", "LHR", 450, "T3", "T3")],
            [120], 51000, "ECONOMY", 7,
        ),
        _CatalogueEntry(
            "TDC-QR0579", 300,
            [_Leg("QR", "QR579", "DEL", "DOH", 250, "T3", "T1"), _Leg("QR", "QR003", "DOH", "LHR", 440, "T1", "T4")],
            [150], 49500, "ECONOMY", 3,
        ),
        _CatalogueEntry(
            "TDC-TK0717", 420,
            [_Leg("TK", "TK717", "DEL", "IST", 375, "T3", "T1"), _Leg("TK", "TK1979", "IST", "LHR", 245, "T1", "T2")],
            [180], 47000, "ECONOMY", 8,
        ),
        _CatalogueEntry(
            "TDC-AF0225", 200,
            [_Leg("AF", "AF225", "DEL", "CDG", 520, "T3", "T2"), _Leg("AF", "AF1680", "CDG", "LHR", 90, "T2", "T4")],
            [110], 66000, "ECONOMY", 2,
        ),
        _CatalogueEntry(
            "TDC-KL0872", 260,
            [_Leg("KL", "KL872", "DEL", "AMS", 525, "T3", "T1"), _Leg("KL", "KL1015", "AMS", "LHR", 80, "T1", "T4")],
            [130], 64000, "ECONOMY", 4,
        ),
        _CatalogueEntry(
            "TDC-SQ0403", 330,
            [_Leg("SQ", "SQ403", "DEL", "SIN", 335, "T3", "T3"), _Leg("SQ", "SQ318", "SIN", "LHR", 800, "T3", "T2")],
            [240], 58000, "ECONOMY", 6,
        ),
        _CatalogueEntry("TDC-UK0017", 50, [_Leg("UK", "UK17", "DEL", "LHR", 570, "T3", "T4")], [], 76000, "ECONOMY", 5),
        _CatalogueEntry("TDC-AI0131", 480, [_Leg("AI", "AI131", "DEL", "LHR", 545, "T3", "T2")], [], 88000, "ECONOMY", 5),
        _CatalogueEntry(
            "TDC-WY0246", 150,
            [
                _Leg("WY", "WY246", "DEL", "MCT", 210, "T3", "T1"),
                _Leg("WY", "WY117", "MCT", "FRA", 420, "T1", "T1"),
                _Leg("LH", "LH906", "FRA", "LHR", 110, "T1", "T2"),
            ],
            [90, 100], 42000, "ECONOMY", 9,
        ),
        _CatalogueEntry(
            "TDC-GF0270", 210,
            [_Leg("GF", "GF270", "DEL", "BAH", 300, "T3", "T1"), _Leg("GF", "GF3", "BAH", "LHR", 420, "T1", "T4")],
            [430], 43000, "ECONOMY", 6,
        ),
        _CatalogueEntry("TDC-BA0138", 100, [_Leg("BA", "BA138", "DEL", "LHR", 565, "T3", "T5")], [], 82000, "BUSINESS", 2),
        _CatalogueEntry(
            "TDC-IX1183", 300, [_Leg("IX", "IX1183", "JAI", "LHR", 600, "T2", "T3")], [], 45000, "ECONOMY", 8,
            origin_override="JAI",
        ),
        _CatalogueEntry(
            "TDC-LX0147", 270,
            [_Leg("LX", "LX147", "DEL", "ZRH", 465, "T3", "T2"), _Leg("LX", "LX330", "ZRH", "LHR", 105, "T2", "T2")],
            [105], 63000, "ECONOMY", 6,
        ),
        _CatalogueEntry(
            "TDC-ET0687", 180,
            [_Leg("ET", "ET687", "DEL", "ADD", 330, "T3", "T2"), _Leg("ET", "ET706", "ADD", "LHR", 460, "T2", "T2")],
            [40], 45000, "ECONOMY", 7,
        ),
    ]


# Process-local idempotency store for bookings. The durable guarantee lives in
# the `bookings` table; this mirrors how a real vendor de-duplicates on key.
_BOOKING_LEDGER: dict[str, BookingResult] = {}
_ATTEMPTS: dict[str, int] = {}


def reset_ledger() -> None:
    _BOOKING_LEDGER.clear()
    _ATTEMPTS.clear()


def _drift_pct(offer_id: str) -> float:
    """Stable pseudo price movement in [-3.0, +6.0] percent."""
    digest = hashlib.md5(offer_id.encode()).hexdigest()
    raw = int(digest[:6], 16) % 901  # 0..900
    return round((raw / 100.0) - 3.0, 2)


class MockFlightProvider:
    name = "mock-flight"

    def __init__(self, script: FailureScript | None = None) -> None:
        self.script = script or FailureScript()
        self._offers: dict[str, FlightOffer] = {}

    # ------------------------------------------------------------------ search
    def search(self, request: SearchRequest) -> list[FlightOffer]:
        if self.script.force_no_alternatives:
            return []

        base = as_utc(request.reference_departure or request.earliest_departure)
        offers: list[FlightOffer] = []
        for entry in _catalogue():
            cursor = base + timedelta(minutes=entry.departure_offset)
            segments: list[Segment] = []
            for index, leg in enumerate(entry.legs):
                if index:
                    cursor = cursor + timedelta(minutes=entry.layovers[index - 1])
                arrival = cursor + timedelta(minutes=leg.minutes)
                segments.append(
                    Segment(
                        carrier=leg.carrier,
                        flight_number=leg.number,
                        origin=leg.origin,
                        destination=leg.destination,
                        departure=cursor,
                        arrival=arrival,
                        origin_terminal=leg.origin_terminal,
                        destination_terminal=leg.destination_terminal,
                    )
                )
                cursor = arrival
            offer = FlightOffer(
                offer_id=entry.offer_id,
                provider=self.name,
                segments=segments,
                price=entry.price,
                currency="INR",
                cabin=entry.cabin,
                seats_available=entry.seats,
                refundable=entry.refundable,
                source_ref=f"MOCK-{entry.offer_id}",
                meta={"tags": entry.tags},
            )
            offers.append(offer)
            self._offers[offer.offer_id] = offer

        if request.exclude_flight_numbers:
            excluded = set(request.exclude_flight_numbers)
            offers = [
                o for o in offers if not any(s.flight_number in excluded for s in o.segments)
            ]
        return offers[: request.max_results] if request.max_results else offers

    # ------------------------------------------------------------ revalidation
    def revalidate(self, offer_id: str, *, attempt_rank: int = 0) -> RevalidationResult:
        offer = self._offers.get(offer_id)
        if offer is None:
            raise ProviderError(f"Unknown offer {offer_id}", code="OFFER_NOT_FOUND")

        now = datetime.now(tz=timezone.utc).isoformat()
        if attempt_rank in self.script.fail_revalidation_ranks:
            return RevalidationResult(
                offer_id=offer_id,
                available=False,
                price=offer.price,
                currency=offer.currency,
                seats_available=0,
                reason="Fare class sold out while the option was being evaluated.",
                checked_at=now,
            )

        drift = _drift_pct(offer_id)
        new_price = round(offer.price * (1 + drift / 100.0), 2)
        offer.price = new_price
        return RevalidationResult(
            offer_id=offer_id,
            available=True,
            price=new_price,
            currency=offer.currency,
            seats_available=offer.seats_available,
            price_changed_pct=drift,
            reason="Live inventory confirmed.",
            checked_at=now,
        )

    # ----------------------------------------------------------------- booking
    def book(
        self,
        offer_id: str,
        *,
        passenger: dict,
        idempotency_key: str,
        attempt_rank: int = 0,
    ) -> BookingResult:
        if idempotency_key in _BOOKING_LEDGER:
            replay = _BOOKING_LEDGER[idempotency_key]
            return BookingResult(**{**replay.__dict__, "idempotent_replay": True})

        offer = self._offers.get(offer_id)
        if offer is None:
            raise ProviderError(f"Unknown offer {offer_id}", code="OFFER_NOT_FOUND")

        if attempt_rank in self.script.fail_booking_ranks:
            _ATTEMPTS[idempotency_key] = _ATTEMPTS.get(idempotency_key, 0) + 1
            if _ATTEMPTS[idempotency_key] == 1:
                raise TransientProviderError(
                    "Airline booking gateway timed out.", code="GATEWAY_TIMEOUT"
                )
            raise ProviderError(
                "Airline declined the ticketing request for this fare.", code="TICKETING_DECLINED"
            )

        suffix = hashlib.md5(idempotency_key.encode()).hexdigest()[:6].upper()
        result = BookingResult(
            offer_id=offer_id,
            status="CONFIRMED",
            provider_ref=f"MOCKBK-{suffix}",
            price=offer.price,
            currency=offer.currency,
            pnr=f"{offer.segments[0].carrier}{suffix[:4]}",
        )
        _BOOKING_LEDGER[idempotency_key] = result
        return result
