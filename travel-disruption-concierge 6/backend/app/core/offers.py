from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime

from app.core.timing import as_utc

CABIN_RANK = {"ECONOMY": 0, "PREMIUM_ECONOMY": 1, "BUSINESS": 2, "FIRST": 3}


@dataclass
class Segment:
    carrier: str
    flight_number: str
    origin: str
    destination: str
    departure: datetime
    arrival: datetime
    origin_terminal: str = ""
    destination_terminal: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d["departure"] = as_utc(self.departure).isoformat()
        d["arrival"] = as_utc(self.arrival).isoformat()
        return d


@dataclass
class FlightOffer:
    offer_id: str
    provider: str
    segments: list[Segment]
    price: float
    currency: str
    cabin: str
    seats_available: int
    refundable: bool = False
    source_ref: str = ""
    meta: dict = field(default_factory=dict)

    # ---- derived, deterministic -------------------------------------------------
    @property
    def origin(self) -> str:
        return self.segments[0].origin

    @property
    def destination(self) -> str:
        return self.segments[-1].destination

    @property
    def departure(self) -> datetime:
        return as_utc(self.segments[0].departure)

    @property
    def arrival(self) -> datetime:
        return as_utc(self.segments[-1].arrival)

    @property
    def stops(self) -> int:
        return len(self.segments) - 1

    @property
    def duration_minutes(self) -> int:
        return int((self.arrival - self.departure).total_seconds() // 60)

    @property
    def carriers(self) -> list[str]:
        return sorted({s.carrier for s in self.segments})

    def layovers(self) -> list[dict]:
        out: list[dict] = []
        for prev, nxt in zip(self.segments, self.segments[1:]):
            minutes = int((as_utc(nxt.departure) - as_utc(prev.arrival)).total_seconds() // 60)
            overnight = _crosses_night(as_utc(prev.arrival), as_utc(nxt.departure))
            out.append(
                {
                    "airport": prev.destination,
                    "minutes": minutes,
                    "overnight": overnight,
                    "airport_change": prev.destination != nxt.origin,
                }
            )
        return out

    def to_dict(self) -> dict:
        return {
            "offer_id": self.offer_id,
            "provider": self.provider,
            "segments": [s.to_dict() for s in self.segments],
            "price": self.price,
            "currency": self.currency,
            "cabin": self.cabin,
            "seats_available": self.seats_available,
            "refundable": self.refundable,
            "source_ref": self.source_ref,
            "origin": self.origin,
            "destination": self.destination,
            "departure": self.departure.isoformat(),
            "arrival": self.arrival.isoformat(),
            "stops": self.stops,
            "duration_minutes": self.duration_minutes,
            "carriers": self.carriers,
            "layovers": self.layovers(),
            "meta": self.meta,
        }


def _crosses_night(arrival: datetime, departure: datetime) -> bool:
    """A layover is 'overnight' when it is long and spans local small hours.

    Deterministic approximation: >= 6h and covering any hour in [00:00, 05:00) UTC.
    """
    minutes = int((departure - arrival).total_seconds() // 60)
    if minutes < 360:
        return False
    cursor = arrival
    from datetime import timedelta

    while cursor < departure:
        if 0 <= cursor.hour < 5:
            return True
        cursor += timedelta(hours=1)
    return departure.hour < 5


def offer_from_dict(data: dict) -> FlightOffer:
    from dateutil import parser

    segments = [
        Segment(
            carrier=s["carrier"],
            flight_number=s["flight_number"],
            origin=s["origin"],
            destination=s["destination"],
            departure=parser.isoparse(s["departure"]),
            arrival=parser.isoparse(s["arrival"]),
            origin_terminal=s.get("origin_terminal", ""),
            destination_terminal=s.get("destination_terminal", ""),
        )
        for s in data["segments"]
    ]
    return FlightOffer(
        offer_id=data["offer_id"],
        provider=data.get("provider", "mock"),
        segments=segments,
        price=float(data["price"]),
        currency=data.get("currency", "INR"),
        cabin=data.get("cabin", "ECONOMY"),
        seats_available=int(data.get("seats_available", 1)),
        refundable=bool(data.get("refundable", False)),
        source_ref=data.get("source_ref", ""),
        meta=data.get("meta", {}),
    )
