from __future__ import annotations

from datetime import timedelta

import pytest

from app.core import idempotency
from app.core.detection import detect, record_disruption, scan_trip
from app.core.policy import PolicyRules
from app.core.state import InvalidTransition, assert_transition, can_transition, is_terminal
from app.core.timing import as_utc
from app.models import DisruptionType, FlightStatus, RunState

RULES = PolicyRules(preferred_airlines=("AI",))


def legs(trip):
    return sorted(trip.flights, key=lambda f: f.sequence)


def test_no_disruption_when_everything_is_on_time(db, trip):
    assert scan_trip(db, trip, rules=RULES) == []


def test_missed_connection_detected_for_core_demo(db, trip):
    one, two = legs(trip)
    one.estimated_arrival = as_utc(one.scheduled_arrival) + timedelta(minutes=70)
    one.status = FlightStatus.DELAYED.value
    db.commit()

    found = scan_trip(db, trip, rules=RULES)
    assert [d.type for d in found] == [DisruptionType.MISSED_CONNECTION.value]
    connection = found[0].detail["connection"]
    assert connection["available_minutes"] == 20
    assert connection["required_minutes"] == 85
    assert connection["slack_minutes"] == -65
    assert found[0].detail["outbound_flight_id"] == two.id


def test_major_delay_detected_above_threshold(db, trip):
    one, _ = legs(trip)
    one.estimated_arrival = as_utc(one.scheduled_arrival) + timedelta(minutes=190)
    db.commit()
    found = detect(flight=one, next_flight=None, rules=RULES, delay_threshold_minutes=120)
    assert [d.type for d in found] == [DisruptionType.MAJOR_DELAY.value]
    assert found[0].detail["delay_minutes"] == 190


def test_delay_below_threshold_alone_is_not_a_disruption(db, trip):
    one, _ = legs(trip)
    one.estimated_arrival = as_utc(one.scheduled_arrival) + timedelta(minutes=70)
    db.commit()
    assert detect(flight=one, next_flight=None, rules=RULES) == []


def test_cancellation_outranks_other_signals(db, trip):
    one, two = legs(trip)
    two.status = FlightStatus.CANCELLED.value
    db.commit()
    found = scan_trip(db, trip, rules=RULES)
    assert found[0].type == DisruptionType.CANCELLATION.value
    assert found[0].severity == "CRITICAL"


def test_duplicate_disruption_is_not_recorded_twice(db, trip):
    one, _ = legs(trip)
    one.estimated_arrival = as_utc(one.scheduled_arrival) + timedelta(minutes=70)
    db.commit()
    detection = scan_trip(db, trip, rules=RULES)[0]

    first, created_first = record_disruption(db, trip, detection)
    db.commit()
    second, created_second = record_disruption(db, trip, detection)
    db.commit()

    assert created_first is True
    assert created_second is False
    assert first.id == second.id


def test_changed_estimate_produces_a_new_event(db, trip):
    one, _ = legs(trip)
    one.estimated_arrival = as_utc(one.scheduled_arrival) + timedelta(minutes=70)
    db.commit()
    first, _ = record_disruption(db, trip, scan_trip(db, trip, rules=RULES)[0])

    one.estimated_arrival = as_utc(one.scheduled_arrival) + timedelta(minutes=110)
    db.commit()
    second, created = record_disruption(db, trip, scan_trip(db, trip, rules=RULES)[0])

    assert created is True
    assert first.id != second.id


def test_state_machine_allows_the_happy_path():
    path = [
        RunState.DETECTED,
        RunState.SEARCHING,
        RunState.FILTERING,
        RunState.RANKING,
        RunState.REVALIDATING,
        RunState.BOOKING,
        RunState.BOOKED,
        RunState.UPDATING_HOTEL,
        RunState.NOTIFYING,
        RunState.COMPLETED,
    ]
    for current, target in zip(path, path[1:]):
        assert_transition(current, target)
    assert is_terminal(RunState.COMPLETED)


def test_state_machine_blocks_illegal_moves():
    assert can_transition(RunState.DETECTED, RunState.BOOKED) is False
    with pytest.raises(InvalidTransition):
        assert_transition(RunState.COMPLETED, RunState.SEARCHING)
    with pytest.raises(InvalidTransition):
        assert_transition(RunState.FAILED_NO_OPTIONS, RunState.BOOKING)


def test_idempotency_claim_is_won_once(db):
    key = idempotency.make_key("booking", "run-1", "offer-1")
    assert idempotency.claim(db, key, "booking") is True
    db.commit()
    assert idempotency.claim(db, key, "booking") is False


def test_idempotency_key_is_hashed_when_long():
    key = idempotency.make_key("x" * 300)
    assert len(key) == 64
