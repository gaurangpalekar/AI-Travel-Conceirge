from __future__ import annotations

from app.core.timing import as_utc
from app.models import (
    AgentRun,
    Booking,
    DisruptionEvent,
    Flight,
    HotelBooking,
    Notification,
    OfferRecord,
    Policy,
    RecoveryRun,
    RecoveryStep,
    Trip,
)


def agent_run_json(agent_run: AgentRun) -> dict:
    return {
        "id": agent_run.id,
        "task": agent_run.task,
        "provider": agent_run.provider,
        "model": agent_run.model,
        "status": agent_run.status,
        "used_fallback": agent_run.used_fallback,
        "latency_ms": agent_run.latency_ms,
        "output": agent_run.output_data,
        "error": agent_run.error,
        "created_at": iso(agent_run.created_at),
    }


def iso(value):
    return as_utc(value).isoformat() if value else None


def flight_json(flight: Flight) -> dict:
    return {
        "id": flight.id,
        "sequence": flight.sequence,
        "carrier": flight.carrier,
        "flight_number": flight.flight_number,
        "label": f"{flight.carrier}{flight.flight_number}",
        "origin": flight.origin,
        "destination": flight.destination,
        "origin_terminal": flight.origin_terminal,
        "destination_terminal": flight.destination_terminal,
        "origin_tz": flight.origin_tz,
        "destination_tz": flight.destination_tz,
        "scheduled_departure": iso(flight.scheduled_departure),
        "scheduled_arrival": iso(flight.scheduled_arrival),
        "estimated_departure": iso(flight.estimated_departure),
        "estimated_arrival": iso(flight.estimated_arrival),
        "status": flight.status,
        "cabin": flight.cabin,
        "fare_amount": flight.fare_amount,
        "currency": flight.currency,
        "pnr": flight.pnr,
        "delay_minutes": flight.delay_minutes,
        "is_replacement": flight.is_replacement,
        "replaces_flight_id": flight.replaces_flight_id,
    }


def hotel_json(hotel: HotelBooking) -> dict:
    return {
        "id": hotel.id,
        "provider_ref": hotel.provider_ref,
        "hotel_name": hotel.hotel_name,
        "city": hotel.city,
        "check_in": hotel.check_in.isoformat(),
        "check_out": hotel.check_out.isoformat(),
        "expected_arrival": iso(hotel.expected_arrival),
        "rate_amount": hotel.rate_amount,
        "currency": hotel.currency,
        "status": hotel.status,
        "last_note": hotel.last_note,
    }


def policy_json(policy: Policy) -> dict:
    return {
        "max_price": policy.max_price,
        "currency": policy.currency,
        "min_cabin": policy.min_cabin,
        "preferred_airlines": policy.preferred_airlines or [],
        "blocked_airlines": policy.blocked_airlines or [],
        "max_stops": policy.max_stops,
        "max_arrival_delay_minutes": policy.max_arrival_delay_minutes,
        "allow_airport_change": policy.allow_airport_change,
        "allow_overnight_layover": policy.allow_overnight_layover,
        "min_layover_minutes": policy.min_layover_minutes,
        "minimum_connection_minutes": policy.minimum_connection_minutes,
        "safety_buffer_minutes": policy.safety_buffer_minutes,
        "auto_rebook_enabled": policy.auto_rebook_enabled,
        "require_traveller_consent": policy.require_traveller_consent,
        "auto_rebook_max_price": policy.auto_rebook_max_price,
        "auto_hotel_update_enabled": policy.auto_hotel_update_enabled,
        "weight_cost": policy.weight_cost,
        "weight_arrival": policy.weight_arrival,
        "weight_stops": policy.weight_stops,
        "weight_airline": policy.weight_airline,
        "weight_risk": policy.weight_risk,
    }


def event_json(event: DisruptionEvent) -> dict:
    return {
        "id": event.id,
        "trip_id": event.trip_id,
        "flight_id": event.flight_id,
        "event_key": event.event_key,
        "type": event.type,
        "severity": event.severity,
        "source": event.source,
        "headline": event.headline,
        "detail": event.detail,
        "detected_at": iso(event.detected_at),
        "acknowledged": event.acknowledged,
    }


def step_json(step: RecoveryStep) -> dict:
    return {
        "id": step.id,
        "run_id": step.run_id,
        "sequence": step.sequence,
        "key": step.key,
        "title": step.title,
        "status": step.status,
        "message": step.message,
        "detail": step.detail,
        "started_at": iso(step.started_at),
        "ended_at": iso(step.ended_at),
    }


def offer_json(record: OfferRecord) -> dict:
    return {
        "id": record.id,
        "offer_id": record.offer_id,
        "rank": record.rank,
        "score": record.score,
        "valid": record.valid,
        "rejections": record.rejections,
        "breakdown": record.breakdown,
        "outcome": record.outcome,
        "offer": record.payload,
    }


def run_json(run: RecoveryRun, *, include_steps: bool = True, include_offers: bool = False) -> dict:
    data = {
        "id": run.id,
        "trip_id": run.trip_id,
        "disruption_event_id": run.disruption_event_id,
        "state": run.state,
        "started_at": iso(run.started_at),
        "ended_at": iso(run.ended_at),
        "selected_offer_id": run.selected_offer_id,
        "offers_seen": run.offers_seen,
        "offers_valid": run.offers_valid,
        "attempts": run.attempts,
        "hotel_updated": run.hotel_updated,
        "notified": run.notified,
        "failure_reason": run.failure_reason,
        "manual_actions": run.manual_actions or [],
        "explanation": run.explanation,
        "correlation_id": run.correlation_id,
        "agent_runs": [agent_run_json(agent_run) for agent_run in run.agent_runs],
    }
    if include_steps:
        data["steps"] = [step_json(s) for s in run.steps]
    if include_offers:
        data["offers"] = [offer_json(o) for o in run.offers]
    return data


def booking_json(booking: Booking) -> dict:
    return {
        "id": booking.id,
        "run_id": booking.run_id,
        "offer_id": booking.offer_id,
        "status": booking.status,
        "provider_ref": booking.provider_ref,
        "price": booking.price,
        "currency": booking.currency,
        "attempt": booking.attempt,
        "error": booking.error,
        "idempotency_key": booking.idempotency_key,
        "created_at": iso(booking.created_at),
    }


def notification_json(note: Notification) -> dict:
    return {
        "id": note.id,
        "trip_id": note.trip_id,
        "run_id": note.run_id,
        "channel": note.channel,
        "recipient": note.recipient,
        "subject": note.subject,
        "body": note.body,
        "status": note.status,
        "generated_by": note.generated_by,
        "created_at": iso(note.created_at),
    }


def trip_json(trip: Trip, *, deep: bool = False) -> dict:
    data = {
        "id": trip.id,
        "code": trip.code,
        "origin": trip.origin,
        "destination": trip.destination,
        "purpose": trip.purpose,
        "status": trip.status,
        "record_locator": trip.record_locator,
        "traveller": {
            "id": trip.traveller.id,
            "full_name": trip.traveller.full_name,
            "email": trip.traveller.email,
            "phone": trip.traveller.phone,
            "loyalty_tier": trip.traveller.loyalty_tier,
        },
        "flights": [flight_json(f) for f in sorted(trip.flights, key=lambda f: f.sequence)],
        "hotels": [hotel_json(h) for h in trip.hotels],
    }
    if deep and trip.policy:
        data["policy"] = policy_json(trip.policy)
    return data
