from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import extract, func
from sqlalchemy.orm import Session

from app.api.events import ingest
from app.config import settings
from app.db import get_db
from app.models import ExternalApiCall, ExternalDataSnapshot, Flight, Trip
from app.providers.aviationstack_status import AviationstackStatusProvider
from app.providers.base import ProviderError
from app.providers.rapidapi_travel import RapidApiTravelProvider
from app.schemas import ExternalFlightSearchRequest, ExternalHotelSearchRequest, FlightStatusEvent

router = APIRouter(prefix="/api/external", tags=["external providers"])


def _fingerprint(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def _log(
    db: Session, provider: str, operation: str, *, trip_id: str | None = None,
    success: bool = True, status_code: int = 200, latency_ms: int = 0,
    error: str = "", request_meta: dict | None = None,
) -> None:
    db.add(
        ExternalApiCall(
            provider=provider,
            operation=operation,
            trip_id=trip_id,
            success=success,
            status_code=status_code,
            latency_ms=latency_ms,
            error=error,
            request_meta=request_meta or {},
        )
    )


@router.get("/providers")
def provider_state(db: Session = Depends(get_db)) -> dict:
    now = datetime.now(timezone.utc)
    aviation_calls = (
        db.query(func.count(ExternalApiCall.id))
        .filter(
            ExternalApiCall.provider == "aviationstack",
            extract("year", ExternalApiCall.created_at) == now.year,
            extract("month", ExternalApiCall.created_at) == now.month,
        )
        .scalar()
        or 0
    )
    return {
        "status": {
            "configured": bool(settings.aviationstack_api_key),
            "provider": settings.flight_status_provider,
            "calls_this_month": aviation_calls,
            "monthly_limit": settings.aviationstack_monthly_limit,
        },
        "flight_search": {
            "configured": bool(settings.rapidapi_key),
            "provider": settings.flight_search_provider,
            "host": settings.rapidapi_flight_host,
        },
        "hotel_search": {
            "configured": bool(settings.rapidapi_key),
            "provider": settings.hotel_search_provider,
            "host": settings.rapidapi_hotel_host,
        },
        "fallback": {"flight_search": "mock", "hotel_search": "mock", "database_preserved": True},
    }


@router.post("/trips/{trip_code}/refresh-status")
def refresh_status(
    trip_code: str,
    background: BackgroundTasks,
    flight_number: str | None = None,
    db: Session = Depends(get_db),
) -> dict:
    trip = db.query(Trip).filter(Trip.code == trip_code).one_or_none()
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")
    flights = sorted(trip.flights, key=lambda item: item.sequence)
    flight = next(
        (
            item
            for item in flights
            if not flight_number
            or f"{item.carrier}{item.flight_number}".upper() == flight_number.upper().replace(" ", "")
        ),
        None,
    )
    if not flight:
        raise HTTPException(status_code=404, detail="Flight not found on this trip")
    calls = db.query(func.count(ExternalApiCall.id)).filter(
        ExternalApiCall.provider == "aviationstack",
        extract("year", ExternalApiCall.created_at) == datetime.now(timezone.utc).year,
        extract("month", ExternalApiCall.created_at) == datetime.now(timezone.utc).month,
    ).scalar() or 0
    if calls >= settings.aviationstack_monthly_limit:
        raise HTTPException(status_code=429, detail="Aviationstack monthly safety limit reached.")
    label = f"{flight.carrier}{flight.flight_number}"
    try:
        result = AviationstackStatusProvider().fetch(label, flight.scheduled_departure.date())
    except ProviderError as exc:
        _log(db, "aviationstack", "flight_status", trip_id=trip.id, success=False, error=str(exc))
        db.commit()
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    normalized = {
        "flight_number": result.flight_number,
        "status": result.status,
        "estimated_departure": result.estimated_departure.isoformat() if result.estimated_departure else None,
        "estimated_arrival": result.estimated_arrival.isoformat() if result.estimated_arrival else None,
        "delay_minutes": result.delay_minutes,
        "departure_terminal": result.departure_terminal,
        "departure_gate": result.departure_gate,
        "arrival_terminal": result.arrival_terminal,
        "arrival_gate": result.arrival_gate,
    }
    db.add(
        ExternalDataSnapshot(
            provider="aviationstack",
            kind="flight_status",
            trip_id=trip.id,
            external_id=result.external_id,
            fingerprint=_fingerprint(normalized),
            normalized=normalized,
            raw=result.raw,
        )
    )
    _log(
        db, "aviationstack", "flight_status", trip_id=trip.id,
        latency_ms=result.latency_ms, request_meta={"flight_number": label},
    )
    db.commit()
    event = FlightStatusEvent(
        trip_code=trip.code,
        flight_number=label,
        status=result.status,
        estimated_departure=result.estimated_departure,
        estimated_arrival=result.estimated_arrival,
        source="aviationstack",
        event_id=_fingerprint(normalized),
    )
    outcome = ingest(db, event, background, start_recovery=False)
    return {"source": "aviationstack", "live": True, "status": normalized, "outcome": outcome}


@router.post("/search/flights")
def search_flights(payload: ExternalFlightSearchRequest, db: Session = Depends(get_db)) -> dict:
    try:
        offers, meta = RapidApiTravelProvider().search_flights(
            payload.origin, payload.destination, payload.departure_date,
            payload.return_date, payload.adults, payload.currency.upper(),
        )
    except ProviderError as exc:
        _log(db, "rapidapi-sky-scrapper", "flight_search", success=False, error=str(exc))
        db.commit()
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    normalized = {"query": payload.model_dump(mode="json"), "offers": offers}
    db.add(
        ExternalDataSnapshot(
            provider="rapidapi-sky-scrapper", kind="flight_search",
            external_id="", fingerprint=_fingerprint(normalized),
            normalized=normalized, raw=meta["raw"],
        )
    )
    _log(db, "rapidapi-sky-scrapper", "flight_search", latency_ms=meta["latency_ms"])
    db.commit()
    return {"source": "rapidapi-sky-scrapper", "live": True, "offers": offers}


@router.post("/search/hotels")
def search_hotels(payload: ExternalHotelSearchRequest, db: Session = Depends(get_db)) -> dict:
    if payload.check_out <= payload.check_in:
        raise HTTPException(status_code=422, detail="Check-out must be after check-in.")
    try:
        offers, meta = RapidApiTravelProvider().search_hotels(
            payload.destination_id, payload.check_in, payload.check_out,
            payload.adults, payload.rooms, payload.currency.upper(),
        )
    except ProviderError as exc:
        _log(db, "rapidapi-booking-com15", "hotel_search", success=False, error=str(exc))
        db.commit()
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    normalized = {"query": payload.model_dump(mode="json"), "offers": offers}
    db.add(
        ExternalDataSnapshot(
            provider="rapidapi-booking-com15", kind="hotel_search",
            external_id="", fingerprint=_fingerprint(normalized),
            normalized=normalized, raw=meta["raw"],
        )
    )
    _log(db, "rapidapi-booking-com15", "hotel_search", latency_ms=meta["latency_ms"])
    db.commit()
    return {"source": "rapidapi-booking-com15", "live": True, "offers": offers}
