"""Traveller/corporate policy filter.

Every rejection carries a machine-readable code plus a human sentence so the
audit view can explain exactly why an option was dropped.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from app.core.offers import CABIN_RANK, FlightOffer
from app.core.timing import as_utc, minutes_between


@dataclass(frozen=True)
class PolicyRules:
    max_price: float = 85000
    currency: str = "INR"
    min_cabin: str = "ECONOMY"
    preferred_airlines: tuple[str, ...] = ()
    blocked_airlines: tuple[str, ...] = ()
    max_stops: int = 1
    max_arrival_delay_minutes: int = 720
    allow_airport_change: bool = False
    allow_overnight_layover: bool = False
    min_layover_minutes: int = 60
    minimum_connection_minutes: int = 60
    safety_buffer_minutes: int = 10
    auto_rebook_enabled: bool = True
    require_traveller_consent: bool = False
    auto_rebook_max_price: float = 75000
    auto_hotel_update_enabled: bool = True
    weight_cost: float = 0.35
    weight_arrival: float = 0.30
    weight_stops: float = 0.15
    weight_airline: float = 0.10
    weight_risk: float = 0.10

    @classmethod
    def from_model(cls, policy) -> "PolicyRules":
        return cls(
            max_price=policy.max_price,
            currency=policy.currency,
            min_cabin=policy.min_cabin,
            preferred_airlines=tuple(policy.preferred_airlines or ()),
            blocked_airlines=tuple(policy.blocked_airlines or ()),
            max_stops=policy.max_stops,
            max_arrival_delay_minutes=policy.max_arrival_delay_minutes,
            allow_airport_change=policy.allow_airport_change,
            allow_overnight_layover=policy.allow_overnight_layover,
            min_layover_minutes=policy.min_layover_minutes,
            minimum_connection_minutes=policy.minimum_connection_minutes,
            safety_buffer_minutes=policy.safety_buffer_minutes,
            auto_rebook_enabled=policy.auto_rebook_enabled,
            require_traveller_consent=policy.require_traveller_consent,
            auto_rebook_max_price=policy.auto_rebook_max_price,
            auto_hotel_update_enabled=policy.auto_hotel_update_enabled,
            weight_cost=policy.weight_cost,
            weight_arrival=policy.weight_arrival,
            weight_stops=policy.weight_stops,
            weight_airline=policy.weight_airline,
            weight_risk=policy.weight_risk,
        )


@dataclass(frozen=True)
class TripContext:
    """Facts about the disrupted itinerary that the filter needs."""

    origin: str
    destination: str
    original_arrival: datetime
    earliest_departure: datetime  # when the traveller can realistically board
    required_seats: int = 1


@dataclass
class Rejection:
    code: str
    message: str

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message}


@dataclass
class PolicyVerdict:
    valid: bool
    rejections: list[Rejection] = field(default_factory=list)
    facts: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "valid": self.valid,
            "rejections": [r.to_dict() for r in self.rejections],
            "facts": self.facts,
        }


def evaluate_offer(offer: FlightOffer, rules: PolicyRules, ctx: TripContext) -> PolicyVerdict:
    rejections: list[Rejection] = []

    arrival_delay = minutes_between(ctx.original_arrival, offer.arrival)
    lead_minutes = minutes_between(ctx.earliest_departure, offer.departure)
    layovers = offer.layovers()
    min_layover = min((l["minutes"] for l in layovers), default=None)

    if offer.destination != ctx.destination:
        rejections.append(
            Rejection("WRONG_DESTINATION", f"Lands at {offer.destination}, trip ends at {ctx.destination}.")
        )

    if offer.origin != ctx.origin:
        if not rules.allow_airport_change:
            rejections.append(
                Rejection(
                    "AIRPORT_CHANGE_NOT_ALLOWED",
                    f"Departs {offer.origin}, traveller is at {ctx.origin}; airport changes are off.",
                )
            )

    if lead_minutes < 0:
        rejections.append(
            Rejection(
                "NOT_REACHABLE",
                f"Departs {abs(lead_minutes)} min before the traveller can reach the gate.",
            )
        )

    if offer.price > rules.max_price:
        rejections.append(
            Rejection(
                "OVER_BUDGET",
                f"{rules.currency} {offer.price:,.0f} exceeds the {rules.currency} {rules.max_price:,.0f} cap.",
            )
        )

    if CABIN_RANK.get(offer.cabin, 0) < CABIN_RANK.get(rules.min_cabin, 0):
        rejections.append(
            Rejection("CABIN_TOO_LOW", f"{offer.cabin} is below the {rules.min_cabin} minimum.")
        )

    blocked = sorted(set(offer.carriers) & set(rules.blocked_airlines))
    if blocked:
        rejections.append(Rejection("AIRLINE_BLOCKED", f"Carrier {', '.join(blocked)} is blocked."))

    if offer.stops > rules.max_stops:
        rejections.append(
            Rejection("TOO_MANY_STOPS", f"{offer.stops} stops, limit is {rules.max_stops}.")
        )

    if arrival_delay > rules.max_arrival_delay_minutes:
        rejections.append(
            Rejection(
                "ARRIVES_TOO_LATE",
                f"Arrives {arrival_delay} min late, limit is {rules.max_arrival_delay_minutes} min.",
            )
        )

    if offer.seats_available < ctx.required_seats:
        rejections.append(
            Rejection("NO_SEATS", f"Only {offer.seats_available} seat(s) left in this fare.")
        )

    for lay in layovers:
        if lay["airport_change"] and not rules.allow_airport_change:
            rejections.append(
                Rejection(
                    "AIRPORT_CHANGE_NOT_ALLOWED",
                    f"Layover requires changing airports at {lay['airport']}.",
                )
            )
        if lay["overnight"] and not rules.allow_overnight_layover:
            rejections.append(
                Rejection(
                    "OVERNIGHT_LAYOVER",
                    f"{lay['minutes'] // 60}h overnight stop at {lay['airport']} is not allowed.",
                )
            )
        if lay["minutes"] < rules.min_layover_minutes:
            rejections.append(
                Rejection(
                    "LAYOVER_TOO_TIGHT",
                    f"{lay['minutes']} min at {lay['airport']} is under the {rules.min_layover_minutes} min floor.",
                )
            )

    # de-duplicate while preserving order
    seen: set[str] = set()
    unique: list[Rejection] = []
    for r in rejections:
        if r.code not in seen:
            seen.add(r.code)
            unique.append(r)

    return PolicyVerdict(
        valid=not unique,
        rejections=unique,
        facts={
            "arrival_delay_minutes": arrival_delay,
            "lead_minutes": lead_minutes,
            "min_layover_minutes": min_layover,
            "stops": offer.stops,
            "price": offer.price,
            "cabin": offer.cabin,
            "departure_utc": as_utc(offer.departure).isoformat(),
            "arrival_utc": as_utc(offer.arrival).isoformat(),
        },
    )


def requires_approval(offer: FlightOffer, rules: PolicyRules) -> bool:
    """Automation limit: above this price a human signs off."""
    if not rules.auto_rebook_enabled or rules.require_traveller_consent:
        return True
    return offer.price > rules.auto_rebook_max_price
