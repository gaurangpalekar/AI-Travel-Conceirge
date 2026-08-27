from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.core.offers import FlightOffer, Segment
from app.core.policy import PolicyRules, TripContext, evaluate_offer, requires_approval
from app.core.scoring import connection_risk, rank_offers

BASE = datetime(2026, 7, 26, 10, 0, tzinfo=timezone.utc)


def build_offer(
    offer_id: str,
    *,
    price: float = 60000,
    departure_offset: int = 120,
    duration: int = 560,
    stops: int = 0,
    layover: int = 120,
    carrier: str = "AI",
    cabin: str = "ECONOMY",
    origin: str = "DEL",
    seats: int = 5,
) -> FlightOffer:
    departure = BASE + timedelta(minutes=departure_offset)
    if stops == 0:
        segments = [
            Segment(carrier, f"{carrier}100", origin, "LHR", departure, departure + timedelta(minutes=duration))
        ]
    else:
        first = duration // 2
        second = duration - first - layover
        mid_arrival = departure + timedelta(minutes=first)
        second_departure = mid_arrival + timedelta(minutes=layover)
        segments = [
            Segment(carrier, f"{carrier}100", origin, "FRA", departure, mid_arrival),
            Segment(carrier, f"{carrier}200", "FRA", "LHR", second_departure, second_departure + timedelta(minutes=second)),
        ]
    return FlightOffer(
        offer_id=offer_id,
        provider="test",
        segments=segments,
        price=price,
        currency="INR",
        cabin=cabin,
        seats_available=seats,
    )


@pytest.fixture
def rules() -> PolicyRules:
    return PolicyRules(preferred_airlines=("AI", "BA", "VS"))


@pytest.fixture
def ctx() -> TripContext:
    return TripContext(
        origin="DEL",
        destination="LHR",
        original_arrival=BASE + timedelta(minutes=555),
        earliest_departure=BASE + timedelta(minutes=75),
    )


def test_valid_offer_passes(rules, ctx):
    verdict = evaluate_offer(build_offer("ok"), rules, ctx)
    assert verdict.valid is True
    assert verdict.rejections == []


def test_offer_before_traveller_can_board_is_rejected(rules, ctx):
    verdict = evaluate_offer(build_offer("early", departure_offset=45), rules, ctx)
    assert verdict.valid is False
    assert [r.code for r in verdict.rejections] == ["NOT_REACHABLE"]


def test_over_budget_rejected(rules, ctx):
    verdict = evaluate_offer(build_offer("pricey", price=90000), rules, ctx)
    assert "OVER_BUDGET" in [r.code for r in verdict.rejections]


def test_blocked_airline_rejected(ctx):
    rules = PolicyRules(blocked_airlines=("EK",))
    verdict = evaluate_offer(build_offer("blocked", carrier="EK"), rules, ctx)
    assert "AIRLINE_BLOCKED" in [r.code for r in verdict.rejections]


def test_too_many_stops_rejected(rules, ctx):
    offer = build_offer("multi", stops=1)
    offer.segments.append(
        Segment("AI", "AI300", "LHR", "LHR", offer.arrival + timedelta(minutes=90), offer.arrival + timedelta(minutes=160))
    )
    verdict = evaluate_offer(offer, PolicyRules(max_stops=1), ctx)
    assert "TOO_MANY_STOPS" in [r.code for r in verdict.rejections]


def test_arrival_too_late_rejected(rules, ctx):
    verdict = evaluate_offer(build_offer("late", duration=1400), rules, ctx)
    assert "ARRIVES_TOO_LATE" in [r.code for r in verdict.rejections]


def test_airport_change_rejected_when_disallowed(rules, ctx):
    verdict = evaluate_offer(build_offer("other-airport", origin="JAI"), rules, ctx)
    assert "AIRPORT_CHANGE_NOT_ALLOWED" in [r.code for r in verdict.rejections]


def test_tight_layover_rejected(rules, ctx):
    verdict = evaluate_offer(build_offer("tight", stops=1, layover=40), rules, ctx)
    assert "LAYOVER_TOO_TIGHT" in [r.code for r in verdict.rejections]


def test_cabin_floor_enforced(ctx):
    rules = PolicyRules(min_cabin="BUSINESS")
    verdict = evaluate_offer(build_offer("eco", cabin="ECONOMY"), rules, ctx)
    assert "CABIN_TOO_LOW" in [r.code for r in verdict.rejections]


def test_sold_out_offer_rejected(rules, ctx):
    verdict = evaluate_offer(build_offer("empty", seats=0), rules, ctx)
    assert "NO_SEATS" in [r.code for r in verdict.rejections]


def test_ranking_prefers_cheaper_earlier_nonstop(rules, ctx):
    offers = [
        build_offer("expensive-direct", price=82000),
        build_offer("cheap-direct", price=52000),
        build_offer("cheap-onestop", price=52000, stops=1, carrier="LH"),
    ]
    ranked = rank_offers(offers, rules, ctx)
    assert [r.offer.offer_id for r in ranked][0] == "cheap-direct"
    assert ranked[0].rank == 1
    assert ranked[-1].rank == 3


def test_ranking_is_stable_and_repeatable(rules, ctx):
    offers = [build_offer(f"o{i}", price=50000 + i * 1000, departure_offset=100 + i * 10) for i in range(6)]
    first = [r.offer.offer_id for r in rank_offers(offers, rules, ctx)]
    second = [r.offer.offer_id for r in rank_offers(list(reversed(offers)), rules, ctx)]
    assert first == second


def test_connection_risk_scales_with_slack(rules):
    tight = build_offer("tight", stops=1, layover=80)
    roomy = build_offer("roomy", stops=1, layover=220)
    assert connection_risk(tight, rules) > connection_risk(roomy, rules)
    assert connection_risk(build_offer("direct"), rules) == 0.0


def test_approval_gate(rules):
    assert requires_approval(build_offer("cheap", price=60000), rules) is False
    assert requires_approval(build_offer("dear", price=80000), rules) is True
    assert requires_approval(build_offer("cheap", price=1), PolicyRules(auto_rebook_enabled=False)) is True
