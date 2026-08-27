from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.core.timing import (
    assess_connection,
    delay_minutes,
    minutes_between,
    terminal_transfer_minutes,
)

IST = timedelta(hours=5, minutes=30)


def ist(hour: int, minute: int) -> datetime:
    """Local Indian time expressed as UTC."""
    return datetime(2026, 7, 26, hour, minute, tzinfo=timezone.utc) - IST


def test_terminal_transfer_lookup():
    assert terminal_transfer_minutes("DEL", "DEL", "T2", "T3") == 15
    assert terminal_transfer_minutes("DEL", "DEL", "T3", "T3") == 10
    assert terminal_transfer_minutes("DEL", "DEL", "", "T3") == 20  # unknown pairing falls back
    assert terminal_transfer_minutes("DEL", "BOM", "T3", "T2") == 180


def test_core_demo_connection_is_missed():
    """Lands 15:10, connection departs 15:30, MCT 60 + transfer 15 + buffer 10."""
    assessment = assess_connection(
        arrival=ist(15, 10),
        departure=ist(15, 30),
        arrival_airport="DEL",
        departure_airport="DEL",
        arrival_terminal="T2",
        departure_terminal="T3",
        minimum_connection_minutes=60,
        safety_buffer_minutes=10,
    )
    assert assessment.available_minutes == 20
    assert assessment.terminal_transfer_minutes == 15
    assert assessment.required_minutes == 85
    assert assessment.slack_minutes == -65
    assert assessment.feasible is False
    assert assessment.risk == "MISSED"


def test_on_time_connection_holds():
    assessment = assess_connection(
        arrival=ist(14, 0),
        departure=ist(15, 30),
        arrival_airport="DEL",
        departure_airport="DEL",
        arrival_terminal="T2",
        departure_terminal="T3",
        minimum_connection_minutes=60,
        safety_buffer_minutes=10,
    )
    assert assessment.available_minutes == 90
    assert assessment.required_minutes == 85
    assert assessment.slack_minutes == 5
    assert assessment.feasible is True
    # Legal, but only just: the scheduled itinerary has five minutes of slack.
    assert assessment.risk == "TIGHT"


def test_tight_connection_is_flagged_but_legal():
    assessment = assess_connection(
        arrival=ist(14, 40),
        departure=ist(16, 10),
        arrival_airport="DEL",
        departure_airport="DEL",
        arrival_terminal="T3",
        departure_terminal="T3",
        minimum_connection_minutes=60,
        safety_buffer_minutes=15,
    )
    assert assessment.slack_minutes == 5
    assert assessment.feasible is True
    assert assessment.risk == "TIGHT"


def test_airport_change_makes_short_connections_impossible():
    assessment = assess_connection(
        arrival=ist(14, 0),
        departure=ist(17, 0),
        arrival_airport="DEL",
        departure_airport="JAI",
        minimum_connection_minutes=60,
        safety_buffer_minutes=10,
    )
    assert assessment.airport_change is True
    assert assessment.required_minutes == 250
    assert assessment.feasible is False


def test_delay_and_minutes_helpers():
    assert delay_minutes(ist(14, 0), ist(15, 10)) == 70
    assert delay_minutes(ist(14, 0), ist(13, 50)) == -10
    assert minutes_between(ist(10, 0), ist(12, 30)) == 150


def test_assessment_is_pure():
    kwargs = dict(
        arrival=ist(15, 10),
        departure=ist(15, 30),
        arrival_airport="DEL",
        departure_airport="DEL",
        arrival_terminal="T2",
        departure_terminal="T3",
    )
    assert assess_connection(**kwargs) == assess_connection(**kwargs)
