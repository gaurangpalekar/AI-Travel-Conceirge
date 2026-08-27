"""Amadeus Self-Service adapter.

Enabled with FLIGHT_PROVIDER=amadeus plus credentials. Implements the same three
calls as the mock: Flight Offers Search, Flight Offers Price (revalidation) and
Flight Create Orders (booking). Offer payloads are cached in-process between
search and booking because Amadeus requires the original offer object.
"""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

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

CABIN_MAP = {
    "ECONOMY": "ECONOMY",
    "PREMIUM_ECONOMY": "PREMIUM_ECONOMY",
    "BUSINESS": "BUSINESS",
    "FIRST": "FIRST",
}


class AmadeusFlightProvider:
    name = "amadeus"

    def __init__(
        self,
        base_url: str | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        timeout: float = 20.0,
    ) -> None:
        self.base_url = (base_url or settings.amadeus_base_url).rstrip("/")
        self.client_id = client_id or settings.amadeus_client_id
        self.client_secret = client_secret or settings.amadeus_client_secret
        if not self.client_id or not self.client_secret:
            raise ProviderError(
                "AMADEUS_CLIENT_ID and AMADEUS_CLIENT_SECRET are required for the amadeus provider.",
                code="MISSING_CREDENTIALS",
            )
        self.timeout = timeout
        self._token: str = ""
        self._token_expiry: datetime = datetime.now(tz=timezone.utc)
        self._raw_offers: dict[str, dict] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------- auth
    def _access_token(self) -> str:
        with self._lock:
            if self._token and datetime.now(tz=timezone.utc) < self._token_expiry:
                return self._token
            response = httpx.post(
                f"{self.base_url}/v1/security/oauth2/token",
                data={
                    "grant_type": "client_credentials",
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=self.timeout,
            )
            if response.status_code >= 500:
                raise TransientProviderError("Amadeus auth service unavailable.")
            if response.status_code != 200:
                raise ProviderError(f"Amadeus auth failed: {response.text}", code="AUTH_FAILED")
            data = response.json()
            self._token = data["access_token"]
            self._token_expiry = datetime.now(tz=timezone.utc) + timedelta(
                seconds=max(60, int(data.get("expires_in", 1799)) - 60)
            )
            return self._token

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self._access_token()}",
            "Content-Type": "application/json",
        }

    @staticmethod
    def _raise_for_status(response: httpx.Response, action: str) -> None:
        if response.status_code >= 500:
            raise TransientProviderError(f"Amadeus {action} unavailable ({response.status_code}).")
        if response.status_code == 429:
            raise TransientProviderError("Amadeus rate limit hit.")
        if response.status_code >= 400:
            raise ProviderError(f"Amadeus {action} failed: {response.text}", code="AMADEUS_ERROR")

    # ----------------------------------------------------------------- search
    def search(self, request: SearchRequest) -> list[FlightOffer]:
        departure_date = as_utc(request.earliest_departure).date().isoformat()
        params = {
            "originLocationCode": request.origin,
            "destinationLocationCode": request.destination,
            "departureDate": departure_date,
            "adults": request.passengers,
            "travelClass": CABIN_MAP.get(request.cabin, "ECONOMY"),
            "currencyCode": "INR",
            "max": max(request.max_results, 20),
        }
        response = httpx.get(
            f"{self.base_url}/v2/shopping/flight-offers",
            params=params,
            headers=self._headers(),
            timeout=self.timeout,
        )
        self._raise_for_status(response, "flight search")
        body = response.json()
        offers: list[FlightOffer] = []
        for raw in body.get("data", []):
            offer = self._to_offer(raw)
            if offer is None:
                continue
            if offer.departure < as_utc(request.earliest_departure):
                continue
            self._raw_offers[offer.offer_id] = raw
            offers.append(offer)
        return offers

    def _to_offer(self, raw: dict) -> FlightOffer | None:
        itineraries = raw.get("itineraries") or []
        if not itineraries:
            return None
        segments: list[Segment] = []
        for seg in itineraries[0].get("segments", []):
            segments.append(
                Segment(
                    carrier=seg["carrierCode"],
                    flight_number=f"{seg['carrierCode']}{seg['number']}",
                    origin=seg["departure"]["iataCode"],
                    destination=seg["arrival"]["iataCode"],
                    departure=parser.isoparse(seg["departure"]["at"]),
                    arrival=parser.isoparse(seg["arrival"]["at"]),
                    origin_terminal=str(seg["departure"].get("terminal", "")),
                    destination_terminal=str(seg["arrival"].get("terminal", "")),
                )
            )
        if not segments:
            return None
        traveller_pricing = (raw.get("travelerPricings") or [{}])[0]
        fare_details = (traveller_pricing.get("fareDetailsBySegment") or [{}])[0]
        return FlightOffer(
            offer_id=f"AMA-{raw['id']}",
            provider=self.name,
            segments=segments,
            price=float(raw["price"]["grandTotal"]),
            currency=raw["price"].get("currency", "INR"),
            cabin=fare_details.get("cabin", "ECONOMY"),
            seats_available=int(raw.get("numberOfBookableSeats", 1)),
            refundable=bool(
                (traveller_pricing.get("fareDetailsBySegment") or [{}])[0].get("refundable", False)
            ),
            source_ref=raw["id"],
            meta={"validatingAirlineCodes": raw.get("validatingAirlineCodes", [])},
        )

    # ----------------------------------------------------------- revalidation
    def revalidate(self, offer_id: str, *, attempt_rank: int = 0) -> RevalidationResult:
        raw = self._raw_offers.get(offer_id)
        if raw is None:
            raise ProviderError(f"Offer {offer_id} is no longer in the search cache.", code="OFFER_EXPIRED")
        old_price = float(raw["price"]["grandTotal"])
        response = httpx.post(
            f"{self.base_url}/v1/shopping/flight-offers/pricing",
            headers=self._headers(),
            json={"data": {"type": "flight-offers-pricing", "flightOffers": [raw]}},
            timeout=self.timeout,
        )
        if response.status_code == 400:
            return RevalidationResult(
                offer_id=offer_id,
                available=False,
                price=old_price,
                currency=raw["price"].get("currency", "INR"),
                seats_available=0,
                reason="Amadeus rejected the offer at pricing time (inventory gone).",
                checked_at=datetime.now(tz=timezone.utc).isoformat(),
            )
        self._raise_for_status(response, "offer pricing")
        priced = response.json()["data"]["flightOffers"][0]
        self._raw_offers[offer_id] = priced
        new_price = float(priced["price"]["grandTotal"])
        drift = 0.0 if old_price == 0 else round((new_price - old_price) / old_price * 100, 2)
        return RevalidationResult(
            offer_id=offer_id,
            available=True,
            price=new_price,
            currency=priced["price"].get("currency", "INR"),
            seats_available=int(priced.get("numberOfBookableSeats", 1)),
            price_changed_pct=drift,
            reason="Priced against live inventory.",
            checked_at=datetime.now(tz=timezone.utc).isoformat(),
        )

    # ---------------------------------------------------------------- booking
    def book(
        self,
        offer_id: str,
        *,
        passenger: dict,
        idempotency_key: str,
        attempt_rank: int = 0,
    ) -> BookingResult:
        raw = self._raw_offers.get(offer_id)
        if raw is None:
            raise ProviderError(f"Offer {offer_id} is no longer in the search cache.", code="OFFER_EXPIRED")
        name_parts = (passenger.get("full_name") or "Traveller Unknown").split(" ", 1)
        payload = {
            "data": {
                "type": "flight-order",
                "flightOffers": [raw],
                "travelers": [
                    {
                        "id": "1",
                        "dateOfBirth": passenger.get("date_of_birth", "1990-01-01"),
                        "name": {
                            "firstName": name_parts[0].upper(),
                            "lastName": (name_parts[1] if len(name_parts) > 1 else "TRAVELLER").upper(),
                        },
                        "gender": passenger.get("gender", "MALE"),
                        "contact": {
                            "emailAddress": passenger.get("email", "traveller@example.com"),
                            "phones": [
                                {
                                    "deviceType": "MOBILE",
                                    "countryCallingCode": passenger.get("country_code", "91"),
                                    "number": passenger.get("phone_number", "9999999999"),
                                }
                            ],
                        },
                        "documents": passenger.get("documents", []),
                    }
                ],
            }
        }
        headers = self._headers()
        headers["X-Idempotency-Key"] = idempotency_key
        response = httpx.post(
            f"{self.base_url}/v1/booking/flight-orders",
            headers=headers,
            json=payload,
            timeout=self.timeout,
        )
        self._raise_for_status(response, "flight order")
        data = response.json()["data"]
        associated = (data.get("associatedRecords") or [{}])[0]
        return BookingResult(
            offer_id=offer_id,
            status="CONFIRMED",
            provider_ref=data.get("id", ""),
            price=float(data["flightOffers"][0]["price"]["grandTotal"]),
            currency=data["flightOffers"][0]["price"].get("currency", "INR"),
            pnr=associated.get("reference", ""),
        )
