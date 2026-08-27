"""Deterministic timing engine.

Nothing in this module is probabilistic and nothing calls a model. Given the
same inputs it always returns the same answer, which is what makes the
disruption verdict auditable.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone

# Minutes needed to move between terminals at a given airport. Anything not
# listed falls back to DEFAULT_TERMINAL_TRANSFER.
TERMINAL_TRANSFER_MINUTES: dict[tuple[str, str, str], int] = {
    ("DEL", "T2", "T3"): 15,
    ("DEL", "T3", "T2"): 15,
    ("DEL", "T1", "T3"): 35,
    ("DEL", "T3", "T1"): 35,
    ("BOM", "T1", "T2"): 25,
    ("BOM", "T2", "T1"): 25,
    ("LHR", "T2", "T5"): 30,
    ("LHR", "T5", "T2"): 30,
    ("LHR", "T3", "T5"): 25,
    ("LHR", "T5", "T3"): 25,
}
SAME_TERMINAL_MINUTES = 10
DEFAULT_TERMINAL_TRANSFER = 20
AIRPORT_CHANGE_MINUTES = 180

TIGHT_MARGIN_MINUTES = 20  # slack below which a legal connection is still "tight"


def as_utc(value: datetime) -> datetime:
    """Normalise naive datetimes (SQLite round-trips) to UTC-aware."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def minutes_between(start: datetime, end: datetime) -> int:
    return int((as_utc(end) - as_utc(start)).total_seconds() // 60)


def terminal_transfer_minutes(
    arrival_airport: str,
    departure_airport: str,
    arrival_terminal: str = "",
    departure_terminal: str = "",
) -> int:
    if arrival_airport != departure_airport:
        return AIRPORT_CHANGE_MINUTES
    at = (arrival_terminal or "").upper()
    dt = (departure_terminal or "").upper()
    if at and dt and at == dt:
        return SAME_TERMINAL_MINUTES
    if not at or not dt:
        return DEFAULT_TERMINAL_TRANSFER
    return TERMINAL_TRANSFER_MINUTES.get(
        (arrival_airport.upper(), at, dt), DEFAULT_TERMINAL_TRANSFER
    )


@dataclass(frozen=True)
class ConnectionAssessment:
    arrival_airport: str
    departure_airport: str
    arrival_utc: str
    departure_utc: str
    available_minutes: int
    minimum_connection_minutes: int
    terminal_transfer_minutes: int
    safety_buffer_minutes: int
    required_minutes: int
    slack_minutes: int
    feasible: bool
    risk: str  # SAFE | TIGHT | MISSED
    airport_change: bool

    def to_dict(self) -> dict:
        return asdict(self)


def assess_connection(
    *,
    arrival: datetime,
    departure: datetime,
    arrival_airport: str,
    departure_airport: str,
    arrival_terminal: str = "",
    departure_terminal: str = "",
    minimum_connection_minutes: int = 60,
    safety_buffer_minutes: int = 10,
) -> ConnectionAssessment:
    """Core rule: a connection holds when

        available >= MCT + terminal transfer + safety buffer
    """
    transfer = terminal_transfer_minutes(
        arrival_airport, departure_airport, arrival_terminal, departure_terminal
    )
    available = minutes_between(arrival, departure)
    required = minimum_connection_minutes + transfer + safety_buffer_minutes
    slack = available - required
    if slack < 0:
        risk = "MISSED"
    elif slack < TIGHT_MARGIN_MINUTES:
        risk = "TIGHT"
    else:
        risk = "SAFE"
    return ConnectionAssessment(
        arrival_airport=arrival_airport,
        departure_airport=departure_airport,
        arrival_utc=as_utc(arrival).isoformat(),
        departure_utc=as_utc(departure).isoformat(),
        available_minutes=available,
        minimum_connection_minutes=minimum_connection_minutes,
        terminal_transfer_minutes=transfer,
        safety_buffer_minutes=safety_buffer_minutes,
        required_minutes=required,
        slack_minutes=slack,
        feasible=slack >= 0,
        risk=risk,
        airport_change=arrival_airport != departure_airport,
    )


def delay_minutes(scheduled: datetime, estimated: datetime) -> int:
    """Positive when late, negative when early."""
    return minutes_between(scheduled, estimated)


def earliest_feasible_departure(
    *,
    ready_at: datetime,
    ground_minutes: int,
) -> datetime:
    """When can the traveller physically board a replacement flight."""
    from datetime import timedelta

    return as_utc(ready_at) + timedelta(minutes=ground_minutes)
