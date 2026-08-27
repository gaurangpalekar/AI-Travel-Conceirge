"""Disruption detection.

Pure rules first (`detect`), then a thin persistence wrapper that de-duplicates
on a deterministic event key so a feed that redelivers the same update twice
produces exactly one disruption.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.policy import PolicyRules
from app.core.timing import assess_connection, as_utc, delay_minutes
from app.models import DisruptionEvent, DisruptionType, Flight, FlightStatus, Trip, TripStatus

SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
TYPE_PRIORITY = {
    DisruptionType.CANCELLATION.value: 0,
    DisruptionType.MISSED_CONNECTION.value: 1,
    DisruptionType.MAJOR_DELAY.value: 2,
}


@dataclass
class Detection:
    type: str
    severity: str
    headline: str
    flight_id: str
    detail: dict = field(default_factory=dict)

    def event_key(self, trip_code: str, marker: str) -> str:
        return f"{trip_code}:{self.flight_id}:{self.type}:{marker}"


def detect(
    *,
    flight: Flight,
    next_flight: Flight | None,
    rules: PolicyRules,
    delay_threshold_minutes: int = 120,
) -> list[Detection]:
    """Return every disruption that applies to `flight`, highest priority first."""
    found: list[Detection] = []

    if flight.status == FlightStatus.CANCELLED.value:
        found.append(
            Detection(
                type=DisruptionType.CANCELLATION.value,
                severity="CRITICAL",
                headline=f"{flight.carrier}{flight.flight_number} {flight.origin}-{flight.destination} cancelled",
                flight_id=flight.id,
                detail={
                    "flight": f"{flight.carrier}{flight.flight_number}",
                    "origin": flight.origin,
                    "destination": flight.destination,
                    "scheduled_departure": as_utc(flight.scheduled_departure).isoformat(),
                },
            )
        )

    delay = delay_minutes(flight.scheduled_arrival, flight.estimated_arrival)
    if flight.status != FlightStatus.CANCELLED.value and delay >= delay_threshold_minutes:
        found.append(
            Detection(
                type=DisruptionType.MAJOR_DELAY.value,
                severity="HIGH",
                headline=(
                    f"{flight.carrier}{flight.flight_number} delayed {delay} min "
                    f"(threshold {delay_threshold_minutes} min)"
                ),
                flight_id=flight.id,
                detail={
                    "flight": f"{flight.carrier}{flight.flight_number}",
                    "delay_minutes": delay,
                    "threshold_minutes": delay_threshold_minutes,
                    "scheduled_arrival": as_utc(flight.scheduled_arrival).isoformat(),
                    "estimated_arrival": as_utc(flight.estimated_arrival).isoformat(),
                },
            )
        )

    if next_flight is not None and flight.status != FlightStatus.CANCELLED.value:
        assessment = assess_connection(
            arrival=flight.estimated_arrival,
            departure=next_flight.estimated_departure,
            arrival_airport=flight.destination,
            departure_airport=next_flight.origin,
            arrival_terminal=flight.destination_terminal,
            departure_terminal=next_flight.origin_terminal,
            minimum_connection_minutes=rules.minimum_connection_minutes,
            safety_buffer_minutes=rules.safety_buffer_minutes,
        )
        if not assessment.feasible:
            found.append(
                Detection(
                    type=DisruptionType.MISSED_CONNECTION.value,
                    severity="CRITICAL",
                    headline=(
                        f"Connection to {next_flight.carrier}{next_flight.flight_number} at "
                        f"{next_flight.origin} will be missed by {abs(assessment.slack_minutes)} min"
                    ),
                    flight_id=flight.id,
                    detail={
                        "inbound_flight": f"{flight.carrier}{flight.flight_number}",
                        "outbound_flight": f"{next_flight.carrier}{next_flight.flight_number}",
                        "outbound_flight_id": next_flight.id,
                        "delay_minutes": delay,
                        "connection": assessment.to_dict(),
                    },
                )
            )

    found.sort(key=lambda d: (TYPE_PRIORITY.get(d.type, 9), SEVERITY_ORDER.get(d.severity, 9)))
    return found


def marker_for(flight: Flight) -> str:
    """Changes only when the operational picture changes."""
    return f"{flight.status}@{as_utc(flight.estimated_arrival).isoformat()}"


def record_disruption(
    db: Session,
    trip: Trip,
    detection: Detection,
    *,
    source: str = "mock-feed",
    others: list[Detection] | None = None,
) -> tuple[DisruptionEvent, bool]:
    """Returns (event, created). `created=False` means this was a duplicate."""
    flight = db.get(Flight, detection.flight_id)
    key = detection.event_key(trip.code, marker_for(flight)) if flight else detection.event_key(trip.code, "na")

    existing = db.query(DisruptionEvent).filter(DisruptionEvent.event_key == key).one_or_none()
    if existing is not None:
        return existing, False

    detail = dict(detection.detail)
    if others:
        detail["also_detected"] = [
            {"type": o.type, "headline": o.headline, "severity": o.severity} for o in others
        ]

    event = DisruptionEvent(
        trip_id=trip.id,
        flight_id=detection.flight_id,
        event_key=key,
        type=detection.type,
        severity=detection.severity,
        source=source,
        headline=detection.headline,
        detail=detail,
    )
    db.add(event)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.query(DisruptionEvent).filter(DisruptionEvent.event_key == key).one()
        return existing, False

    trip.status = TripStatus.DISRUPTED.value
    db.flush()
    return event, True


def scan_trip(
    db: Session,
    trip: Trip,
    *,
    rules: PolicyRules,
    delay_threshold_minutes: int = 120,
) -> list[Detection]:
    """Run detection across every leg of a trip, in sequence order."""
    flights = sorted(trip.flights, key=lambda f: f.sequence)
    results: list[Detection] = []
    for index, flight in enumerate(flights):
        if flight.status in {FlightStatus.LANDED.value, FlightStatus.REBOOKED.value}:
            continue
        nxt = flights[index + 1] if index + 1 < len(flights) else None
        results.extend(
            detect(
                flight=flight,
                next_flight=nxt,
                rules=rules,
                delay_threshold_minutes=delay_threshold_minutes,
            )
        )
    results.sort(key=lambda d: (TYPE_PRIORITY.get(d.type, 9), SEVERITY_ORDER.get(d.severity, 9)))
    return results


def apply_status_update(
    flight: Flight,
    *,
    status: str | None = None,
    estimated_departure: datetime | None = None,
    estimated_arrival: datetime | None = None,
) -> None:
    if status:
        flight.status = status
    if estimated_departure:
        flight.estimated_departure = as_utc(estimated_departure)
    if estimated_arrival:
        flight.estimated_arrival = as_utc(estimated_arrival)
    if status != FlightStatus.CANCELLED.value and estimated_arrival:
        drift = delay_minutes(flight.scheduled_arrival, flight.estimated_arrival)
        if drift > 0 and flight.status in {FlightStatus.SCHEDULED.value, FlightStatus.DEPARTED.value}:
            flight.status = FlightStatus.DELAYED.value
