"""Deterministic ranking.

Score is a weighted sum of five normalised penalties in [0, 1] where lower is
better. Ties break on price, then arrival, then offer id, so the ordering is
stable across runs and machines.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.core.offers import FlightOffer
from app.core.policy import PolicyRules, TripContext
from app.core.timing import minutes_between

MAX_STOPS_SCALE = 3
RISK_SLACK_TARGET = 120  # minutes of layover slack considered fully safe


@dataclass
class ScoredOffer:
    offer: FlightOffer
    score: float
    rank: int
    breakdown: dict

    def to_dict(self) -> dict:
        return {
            "offer": self.offer.to_dict(),
            "score": self.score,
            "rank": self.rank,
            "breakdown": self.breakdown,
        }


def _normalise(value: float, low: float, high: float) -> float:
    if high <= low:
        return 0.0
    return max(0.0, min(1.0, (value - low) / (high - low)))


def connection_risk(offer: FlightOffer, rules: PolicyRules) -> float:
    """0 = no risk (non-stop), 1 = the tightest legal connection."""
    layovers = offer.layovers()
    if not layovers:
        return 0.0
    worst = 1.0
    for lay in layovers:
        required = rules.min_layover_minutes + rules.safety_buffer_minutes
        slack = lay["minutes"] - required
        risk = 1.0 - _normalise(slack, 0, RISK_SLACK_TARGET)
        worst = min(worst, 1.0 - risk)  # keep the *worst* leg
    return round(1.0 - worst, 4)


def airline_penalty(offer: FlightOffer, rules: PolicyRules) -> float:
    if not rules.preferred_airlines:
        return 0.5
    carriers = set(offer.carriers)
    preferred = set(rules.preferred_airlines)
    if carriers <= preferred:
        return 0.0
    if carriers & preferred:
        return 0.5
    return 1.0


def rank_offers(
    offers: list[FlightOffer], rules: PolicyRules, ctx: TripContext
) -> list[ScoredOffer]:
    if not offers:
        return []

    prices = [o.price for o in offers]
    delays = [minutes_between(ctx.original_arrival, o.arrival) for o in offers]
    lo_price, hi_price = min(prices), max(prices)
    lo_delay, hi_delay = min(delays), max(delays)

    scored: list[ScoredOffer] = []
    for offer in offers:
        delay = minutes_between(ctx.original_arrival, offer.arrival)
        cost_n = _normalise(offer.price, lo_price, hi_price)
        arrival_n = _normalise(delay, lo_delay, hi_delay)
        stops_n = _normalise(offer.stops, 0, MAX_STOPS_SCALE)
        airline_n = airline_penalty(offer, rules)
        risk_n = connection_risk(offer, rules)

        total = (
            rules.weight_cost * cost_n
            + rules.weight_arrival * arrival_n
            + rules.weight_stops * stops_n
            + rules.weight_airline * airline_n
            + rules.weight_risk * risk_n
        )
        scored.append(
            ScoredOffer(
                offer=offer,
                score=round(total, 6),
                rank=0,
                breakdown={
                    "cost": round(cost_n, 4),
                    "arrival": round(arrival_n, 4),
                    "stops": round(stops_n, 4),
                    "airline": round(airline_n, 4),
                    "connection_risk": round(risk_n, 4),
                    "weights": {
                        "cost": rules.weight_cost,
                        "arrival": rules.weight_arrival,
                        "stops": rules.weight_stops,
                        "airline": rules.weight_airline,
                        "connection_risk": rules.weight_risk,
                    },
                    "arrival_delay_minutes": delay,
                },
            )
        )

    scored.sort(key=lambda s: (s.score, s.offer.price, s.offer.arrival, s.offer.offer_id))
    for index, item in enumerate(scored, start=1):
        item.rank = index
    return scored
