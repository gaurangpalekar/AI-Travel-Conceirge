from __future__ import annotations

import time
import hashlib
from datetime import date, datetime, timezone

import httpx
from dateutil import parser

from app.config import settings
from app.core.offers import FlightOffer, Segment
from app.core.timing import as_utc
from app.providers.base import (
    BookingResult,
    ProviderError,
    RevalidationResult,
    SearchRequest,
    TransientProviderError,
)
from app.providers.mock_flight import MockFlightProvider


def flight_offer_from_rapidapi(item: dict, cabin: str) -> FlightOffer | None:
    legs = item.get("legs") or []
    segments: list[Segment] = []
    for leg in legs:
        for raw in leg.get("segments") or [leg]:
            origin = raw.get("origin") or leg.get("origin") or {}
            destination = raw.get("destination") or leg.get("destination") or {}
            carrier = (
                raw.get("marketingCarrier")
                or raw.get("operatingCarrier")
                or ((leg.get("carriers") or {}).get("marketing") or [{}])[0]
            )
            departure = raw.get("departure") or leg.get("departure")
            arrival = raw.get("arrival") or leg.get("arrival")
            if not departure or not arrival:
                continue
            carrier_code = (
                carrier.get("alternateId")
                or carrier.get("displayCode")
                or carrier.get("name")
                or "XX"
            )
            number = str(raw.get("flightNumber") or leg.get("flightNumber") or "").strip()
            parsed_departure = parser.isoparse(departure)
            parsed_arrival = parser.isoparse(arrival)
            segments.append(
                Segment(
                    carrier=str(carrier_code)[:3],
                    flight_number=f"{carrier_code}{number}" if number else str(carrier_code),
                    origin=str(origin.get("displayCode") or origin.get("name") or ""),
                    destination=str(destination.get("displayCode") or destination.get("name") or ""),
                    departure=(
                        parsed_departure
                        if parsed_departure.tzinfo
                        else parsed_departure.replace(tzinfo=timezone.utc)
                    ),
                    arrival=(
                        parsed_arrival
                        if parsed_arrival.tzinfo
                        else parsed_arrival.replace(tzinfo=timezone.utc)
                    ),
                    origin_terminal=str(origin.get("terminal") or ""),
                    destination_terminal=str(destination.get("terminal") or ""),
                )
            )
    if not segments:
        return None
    external_id = item.get("external_id") or hashlib.sha256(
        f"{segments[0].flight_number}:{segments[0].departure.isoformat()}".encode()
    ).hexdigest()[:24]
    return FlightOffer(
        offer_id=f"rapid-{external_id}"[:64],
        provider="rapidapi-sky-scrapper",
        segments=segments,
        price=float(item.get("price") or 0),
        currency=item.get("currency") or "INR",
        cabin=cabin,
        seats_available=1,
        source_ref=str(external_id),
        meta={
            "live": True,
            "deep_link": item.get("deep_link") or "",
            "formatted_price": item.get("formatted_price") or "",
            "booking_mode": "demo",
        },
    )


class RapidApiTravelProvider:
    def __init__(self) -> None:
        if not settings.rapidapi_key:
            raise ProviderError("RAPIDAPI_KEY is not configured.", code="MISSING_CREDENTIALS")

    def _get(self, host: str, path: str, params: dict) -> tuple[dict, int]:
        started = time.perf_counter()
        response = httpx.get(
            f"https://{host}{path}",
            params=params,
            headers={"x-rapidapi-key": settings.rapidapi_key, "x-rapidapi-host": host},
            timeout=30,
        )
        latency = int((time.perf_counter() - started) * 1000)
        if response.status_code == 429:
            raise TransientProviderError("RapidAPI quota or rate limit reached.", code="RATE_LIMIT")
        if response.status_code in {401, 403}:
            message = ""
            try:
                message = str(response.json().get("message") or "")
            except Exception:
                pass
            raise ProviderError(
                message
                or "RapidAPI rejected the key. Rotate it and subscribe to this API in the same account.",
                code="RAPIDAPI_NOT_AUTHORIZED",
            )
        if response.status_code >= 500:
            raise TransientProviderError(f"{host} is temporarily unavailable.")
        if response.status_code != 200:
            raise ProviderError(f"{host} request failed ({response.status_code}): {response.text[:300]}")
        return response.json(), latency

    def resolve_airport(self, query: str) -> tuple[dict, int]:
        body, latency = self._get(
            settings.rapidapi_flight_host,
            "/api/v1/flights/searchAirport",
            {"query": query, "locale": "en-US"},
        )
        rows = body.get("data") or []
        if not rows:
            raise ProviderError(f"No airport found for {query}.", code="NO_AIRPORT")
        first = rows[0]
        # Current Sky Scrapper responses nest the identifiers below
        # navigation.relevantFlightParams; older responses returned them at
        # the top level. Normalise both contracts here.
        flight_params = (
            (first.get("navigation") or {}).get("relevantFlightParams")
            or first.get("relevantFlightParams")
            or first
        )
        sky_id = flight_params.get("skyId")
        entity_id = flight_params.get("entityId") or (first.get("navigation") or {}).get("entityId")
        if not sky_id or not entity_id:
            raise ProviderError(
                f"Sky Scrapper returned an unsupported airport response for {query}.",
                code="INVALID_AIRPORT_RESPONSE",
            )
        return {"skyId": str(sky_id), "entityId": str(entity_id)}, latency

    def search_flights(
        self, origin: str, destination: str, departure: date, return_date: date | None,
        adults: int, currency: str,
    ) -> tuple[list[dict], dict]:
        start, latency_a = self.resolve_airport(origin)
        end, latency_b = self.resolve_airport(destination)
        params = {
            "originSkyId": start["skyId"],
            "destinationSkyId": end["skyId"],
            "originEntityId": start["entityId"],
            "destinationEntityId": end["entityId"],
            "date": departure.isoformat(),
            "adults": adults,
            "currency": currency,
            "countryCode": "IN",
            "market": "en-IN",
            "cabinClass": "economy",
        }
        if return_date:
            params["returnDate"] = return_date.isoformat()
        body, latency_c = self._get(
            settings.rapidapi_flight_host, "/api/v1/flights/searchFlights", params
        )
        rows = (body.get("data") or {}).get("itineraries") or []
        offers = []
        for item in rows[:20]:
            legs = item.get("legs") or []
            offers.append(
                {
                    "external_id": str(item.get("id", "")),
                    "price": float((item.get("price") or {}).get("raw") or 0),
                    "formatted_price": (item.get("price") or {}).get("formatted", ""),
                    "currency": currency,
                    "legs": legs,
                    "deep_link": item.get("deeplink") or item.get("deepLink") or "",
                    "source": "rapidapi-sky-scrapper",
                }
            )
        return offers, {"latency_ms": latency_a + latency_b + latency_c, "raw": body}

    def search_hotels(
        self, destination_id: str, check_in: date, check_out: date, adults: int,
        rooms: int, currency: str,
    ) -> tuple[list[dict], dict]:
        body, latency = self._get(
            settings.rapidapi_hotel_host,
            "/api/v1/hotels/searchHotels",
            {
                "dest_id": destination_id,
                "search_type": "CITY",
                "arrival_date": check_in.isoformat(),
                "departure_date": check_out.isoformat(),
                "adults": adults,
                "room_qty": rooms,
                "page_number": 1,
                "units": "metric",
                "temperature_unit": "c",
                "languagecode": "en-us",
                "currency_code": currency,
                "location": "IN",
            },
        )
        rows = ((body.get("data") or {}).get("hotels") or body.get("result") or [])
        offers = []
        for item in rows[:20]:
            prop = item.get("property") or item
            price = prop.get("priceBreakdown") or prop.get("price_breakdown") or {}
            gross = price.get("grossPrice") or price.get("gross_price") or {}
            offers.append(
                {
                    "external_id": str(prop.get("id") or prop.get("hotel_id") or ""),
                    "name": prop.get("name") or prop.get("hotel_name") or "Hotel",
                    "address": prop.get("address") or "",
                    "review_score": prop.get("reviewScore") or prop.get("review_score"),
                    "price": float(gross.get("value") if isinstance(gross, dict) else gross or 0),
                    "currency": gross.get("currency", currency) if isinstance(gross, dict) else currency,
                    "image": prop.get("photoUrls", [""])[0] if prop.get("photoUrls") else "",
                    "deep_link": prop.get("url") or "",
                    "source": "rapidapi-booking-com15",
                }
            )
        return offers, {"latency_ms": latency, "raw": body}


_recovery_offer_cache: dict[str, FlightOffer] = {}
_recovery_booking_cache: dict[str, BookingResult] = {}


class RapidApiRecoveryFlightProvider:
    """Live shopping with demo ticket confirmation and deterministic fallback."""

    name = "rapidapi-sky-scrapper"

    def __init__(self, script=None) -> None:
        self.fallback = MockFlightProvider(script=script)

    def search(self, request: SearchRequest) -> list[FlightOffer]:
        try:
            rows, _ = RapidApiTravelProvider().search_flights(
                request.origin,
                request.destination,
                as_utc(request.earliest_departure).date(),
                None,
                request.passengers,
                "INR",
            )
            offers = []
            for row in rows:
                offer = flight_offer_from_rapidapi(row, request.cabin)
                if offer is None:
                    continue
                if offer.departure < as_utc(request.earliest_departure):
                    continue
                _recovery_offer_cache[offer.offer_id] = offer
                offers.append(offer)
            if offers:
                return offers[: request.max_results]
        except ProviderError:
            pass
        return self.fallback.search(request)

    def revalidate(self, offer_id: str, *, attempt_rank: int = 0) -> RevalidationResult:
        offer = _recovery_offer_cache.get(offer_id)
        if offer is None:
            return self.fallback.revalidate(offer_id, attempt_rank=attempt_rank)
        return RevalidationResult(
            offer_id=offer_id,
            available=True,
            price=offer.price,
            currency=offer.currency,
            seats_available=offer.seats_available,
            checked_at=datetime.now(timezone.utc).isoformat(),
        )

    def book(
        self,
        offer_id: str,
        *,
        passenger: dict,
        idempotency_key: str,
        attempt_rank: int = 0,
    ) -> BookingResult:
        offer = _recovery_offer_cache.get(offer_id)
        if offer is None:
            return self.fallback.book(
                offer_id,
                passenger=passenger,
                idempotency_key=idempotency_key,
                attempt_rank=attempt_rank,
            )
        if idempotency_key in _recovery_booking_cache:
            result = _recovery_booking_cache[idempotency_key]
            result.idempotent_replay = True
            return result
        reference = f"DEMO-{hashlib.sha256(idempotency_key.encode()).hexdigest()[:10].upper()}"
        result = BookingResult(
            offer_id=offer_id,
            status="CONFIRMED",
            provider_ref=reference,
            pnr=reference,
            price=offer.price,
            currency=offer.currency,
        )
        _recovery_booking_cache[idempotency_key] = result
        return result
