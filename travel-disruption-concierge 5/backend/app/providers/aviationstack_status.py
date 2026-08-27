from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date, datetime

import httpx
from dateutil import parser

from app.config import settings
from app.providers.base import ProviderError, TransientProviderError


@dataclass
class LiveFlightStatus:
    external_id: str
    flight_number: str
    status: str
    estimated_departure: datetime | None
    estimated_arrival: datetime | None
    departure_terminal: str
    departure_gate: str
    arrival_terminal: str
    arrival_gate: str
    delay_minutes: int
    raw: dict
    latency_ms: int


STATUS_MAP = {
    "scheduled": "SCHEDULED",
    "active": "DEPARTED",
    "landed": "LANDED",
    "cancelled": "CANCELLED",
    "diverted": "DELAYED",
    "incident": "DELAYED",
}


class AviationstackStatusProvider:
    name = "aviationstack"

    def fetch(self, flight_number: str, flight_date: date) -> LiveFlightStatus:
        if not settings.aviationstack_api_key:
            raise ProviderError("AVIATIONSTACK_API_KEY is not configured.", code="MISSING_CREDENTIALS")
        started = time.perf_counter()
        response = httpx.get(
            f"{settings.aviationstack_base_url.rstrip('/')}/flights",
            params={
                "access_key": settings.aviationstack_api_key,
                "flight_iata": flight_number.upper().replace(" ", ""),
                "flight_date": flight_date.isoformat(),
                "limit": 10,
            },
            timeout=20,
        )
        latency = int((time.perf_counter() - started) * 1000)
        if response.status_code == 429:
            raise TransientProviderError("Aviationstack monthly or rate limit reached.", code="RATE_LIMIT")
        if response.status_code >= 500:
            raise TransientProviderError("Aviationstack is temporarily unavailable.")
        if response.status_code != 200:
            try:
                detail = (response.json().get("error") or {}).get("message") or ""
            except Exception:
                detail = ""
            raise ProviderError(
                detail or f"Aviationstack request failed ({response.status_code})."
            )
        body = response.json()
        if body.get("error"):
            raise ProviderError(body["error"].get("message", "Aviationstack returned an error."))
        rows = body.get("data") or []
        if not rows:
            raise ProviderError(f"No Aviationstack status found for {flight_number} on {flight_date}.", code="NO_STATUS")
        row = rows[0]
        departure, arrival = row.get("departure") or {}, row.get("arrival") or {}

        def dt(value: str | None) -> datetime | None:
            return parser.isoparse(value) if value else None

        raw_status = str(row.get("flight_status") or "scheduled").lower()
        delay = max(int(departure.get("delay") or 0), int(arrival.get("delay") or 0))
        status = STATUS_MAP.get(raw_status, "DELAYED" if delay else "SCHEDULED")
        if delay and status == "SCHEDULED":
            status = "DELAYED"
        return LiveFlightStatus(
            external_id=str(row.get("flight_date", "")) + ":" + flight_number,
            flight_number=flight_number,
            status=status,
            estimated_departure=dt(departure.get("estimated") or departure.get("actual") or departure.get("scheduled")),
            estimated_arrival=dt(arrival.get("estimated") or arrival.get("actual") or arrival.get("scheduled")),
            departure_terminal=str(departure.get("terminal") or ""),
            departure_gate=str(departure.get("gate") or ""),
            arrival_terminal=str(arrival.get("terminal") or ""),
            arrival_gate=str(arrival.get("gate") or ""),
            delay_minutes=delay,
            raw=row,
            latency_ms=latency,
        )
