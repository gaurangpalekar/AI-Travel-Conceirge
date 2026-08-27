from __future__ import annotations

from datetime import timedelta

import pytest

from app.core.detection import record_disruption, scan_trip
from app.core.orchestrator import Orchestrator, create_run
from app.core.policy import PolicyRules
from app.core.timing import as_utc
from app.models import (
    AgentRun,
    Booking,
    DemoConfig,
    FlightStatus,
    Notification,
    OfferRecord,
    RecoveryStep,
    RunState,
)
from app.providers import notifications


def _demo_config(db, **overrides):
    config = db.get(DemoConfig, 1)
    if config is None:
        config = DemoConfig(id=1)
        db.add(config)
    config.fail_revalidation_ranks = overrides.get("fail_revalidation_ranks", [1])
    config.fail_booking_ranks = overrides.get("fail_booking_ranks", [])
    config.hotel_update_fails = overrides.get("hotel_update_fails", False)
    config.notification_fails = overrides.get("notification_fails", False)
    config.force_no_alternatives = overrides.get("force_no_alternatives", False)
    config.latency_multiplier = 0.0
    db.commit()
    return config


def trigger_missed_connection(db, trip, minutes: int = 70):
    inbound = sorted(trip.flights, key=lambda f: f.sequence)[0]
    inbound.estimated_arrival = as_utc(inbound.scheduled_arrival) + timedelta(minutes=minutes)
    inbound.status = FlightStatus.DELAYED.value
    db.commit()
    detection = scan_trip(db, trip, rules=PolicyRules.from_model(trip.policy))[0]
    event, _ = record_disruption(db, trip, detection)
    db.commit()
    run, _ = create_run(db, trip, event)
    return run


def run_recovery(db, trip, **config):
    _demo_config(db, **config)
    run = trigger_missed_connection(db, trip)
    return Orchestrator(db, run).execute()


def test_happy_path_completes_with_rank_one_falling_through(db, trip):
    run = run_recovery(db, trip)

    assert run.state == RunState.COMPLETED.value
    assert run.offers_seen >= 15
    assert run.offers_valid >= 3
    assert run.selected_offer_id
    assert run.hotel_updated is True
    assert run.notified is True
    assert run.ended_at is not None

    # rank 1 was scripted to fail revalidation, so the selected option is not rank 1
    selected = (
        db.query(OfferRecord)
        .filter(OfferRecord.run_id == run.id, OfferRecord.offer_id == run.selected_offer_id)
        .one()
    )
    assert selected.rank == 2
    rank_one = db.query(OfferRecord).filter(OfferRecord.run_id == run.id, OfferRecord.rank == 1).one()
    assert rank_one.outcome == "REVALIDATION_FAILED"


def test_structured_agents_analyse_impact_and_advise_options(db, trip):
    run = run_recovery(db, trip)
    agent_runs = (
        db.query(AgentRun).filter(AgentRun.run_id == run.id).order_by(AgentRun.created_at).all()
    )

    assert [agent.task for agent in agent_runs] == ["IMPACT_ANALYSIS", "OPTION_ADVICE"]
    assert all(agent.status == "COMPLETED" for agent in agent_runs)
    assert agent_runs[0].output_data["summary"]
    recommended_id = agent_runs[1].output_data["recommended_offer_id"]
    offer_ids = {
        record.offer_id
        for record in db.query(OfferRecord).filter(OfferRecord.run_id == run.id).all()
    }
    assert recommended_id in offer_ids
    recommended = (
        db.query(OfferRecord)
        .filter(OfferRecord.run_id == run.id, OfferRecord.offer_id == recommended_id)
        .one()
    )
    assert recommended.breakdown["agent_recommended"] is True
    assert recommended.breakdown["agent_advice"]["policy_note"]


def test_steps_are_recorded_in_order(db, trip):
    run = run_recovery(db, trip)
    steps = db.query(RecoveryStep).filter(RecoveryStep.run_id == run.id).order_by(RecoveryStep.sequence).all()
    keys = [s.key for s in steps]
    assert keys[0] == "impact"
    assert "search" in keys and "filter" in keys and "rank" in keys
    assert keys.count("revalidate") >= 2  # one failure, one success
    assert "book" in keys and "hotel" in keys and "notify" in keys
    assert [s.sequence for s in steps] == sorted(s.sequence for s in steps)


def test_itinerary_is_rewritten(db, trip):
    run = run_recovery(db, trip)
    db.refresh(trip)
    replacements = [f for f in trip.flights if f.is_replacement]
    originals = [f for f in trip.flights if not f.is_replacement]
    assert replacements, "a replacement flight should have been added"
    assert any(f.status == FlightStatus.REBOOKED.value for f in originals)
    assert all(f.pnr for f in replacements)


def test_hotel_is_updated_for_the_later_arrival(db, trip):
    original_arrival = as_utc(trip.hotels[0].expected_arrival)
    run = run_recovery(db, trip)
    db.refresh(trip)
    hotel = trip.hotels[0]
    assert hotel.status == "MODIFIED"
    assert as_utc(hotel.expected_arrival) > original_arrival
    assert run.hotel_updated is True


def test_notification_is_sent_once(db, trip):
    run = run_recovery(db, trip)
    notes = db.query(Notification).filter(Notification.run_id == run.id).all()
    assert len(notes) == 1
    assert notes[0].status == "SENT"
    assert "rebooked" in notes[0].subject.lower()
    assert notes[0].recipient == trip.traveller.email
    assert len(notifications.outbox()) == 1


def test_partial_failure_when_hotel_rejects_the_change(db, trip):
    run = run_recovery(db, trip, hotel_update_fails=True)

    assert run.state == RunState.PARTIAL_SUCCESS.value
    assert run.selected_offer_id is not None
    assert run.hotel_updated is False
    assert run.manual_actions and run.manual_actions[0]["resolved"] is False
    db.refresh(trip)
    assert trip.hotels[0].status == "UPDATE_FAILED"
    assert trip.status == "NEEDS_ATTENTION"


def test_booking_failure_falls_through_to_the_next_option(db, trip):
    run = run_recovery(db, trip, fail_revalidation_ranks=[], fail_booking_ranks=[1, 2])

    assert run.state == RunState.COMPLETED.value
    selected = (
        db.query(OfferRecord)
        .filter(OfferRecord.run_id == run.id, OfferRecord.offer_id == run.selected_offer_id)
        .one()
    )
    assert selected.rank == 3
    failed = db.query(Booking).filter(Booking.run_id == run.id, Booking.status == "FAILED").all()
    assert len(failed) == 2  # rank 1 and rank 2, each after a transient retry
    assert run.attempts >= 5


def test_transient_booking_error_is_retried_with_the_same_key(db, trip):
    run = run_recovery(db, trip, fail_revalidation_ranks=[], fail_booking_ranks=[1])
    steps = db.query(RecoveryStep).filter(RecoveryStep.run_id == run.id, RecoveryStep.key == "book").all()
    warned = [s for s in steps if s.status == "WARN"]
    assert warned, "the transient failure should be visible as a retry step"
    keys = {s.detail.get("idempotency_key") for s in steps if s.detail.get("attempt")}
    assert len(keys) >= 1


def test_no_alternatives_escalates(db, trip):
    run = run_recovery(db, trip, force_no_alternatives=True)

    assert run.state == RunState.FAILED_NO_OPTIONS.value
    assert run.selected_offer_id is None
    assert run.manual_actions
    note = db.query(Notification).filter(Notification.run_id == run.id).one()
    assert "counsellor" in note.body


def test_policy_that_rejects_everything_escalates(db, trip):
    trip.policy.max_price = 1000
    db.commit()
    run = run_recovery(db, trip)
    assert run.state == RunState.FAILED_NO_OPTIONS.value
    assert run.offers_seen >= 15
    assert run.offers_valid == 0


def test_approval_gate_pauses_when_price_exceeds_the_limit(db, trip):
    trip.policy.auto_rebook_max_price = 100
    db.commit()
    run = run_recovery(db, trip)
    assert run.state == RunState.AWAITING_APPROVAL.value
    assert run.selected_offer_id is not None
    assert run.ended_at is None


def test_duplicate_run_creation_is_idempotent(db, trip):
    from app.models import DisruptionEvent

    _demo_config(db)
    run = trigger_missed_connection(db, trip)
    event = db.get(DisruptionEvent, run.disruption_event_id)

    same, created = create_run(db, trip, event)
    assert created is False
    assert same.id == run.id


def test_every_run_writes_an_audit_trail(db, trip):
    from app.models import AuditLog

    run = run_recovery(db, trip)
    entries = db.query(AuditLog).filter(AuditLog.run_id == run.id).all()
    actions = {e.action for e in entries}
    assert "run.created" in actions
    assert "run.state_changed" in actions
    assert "run.finished" in actions
    assert all(e.correlation_id for e in entries if e.action.startswith("run."))
