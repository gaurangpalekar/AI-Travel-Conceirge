from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app.bus import bus
from app.config import settings
from app.core import idempotency
from app.core.detection import apply_status_update, marker_for, record_disruption, scan_trip
from app.core.orchestrator import audit, create_run, execute_run
from app.ai.writer import TemplateWriter
from app.core.policy import PolicyRules
from app.db import get_db
from app.models import Flight, Notification, Trip
from app.schemas import FlightStatusEvent
from app.serializers import event_json, run_json, trip_json

router = APIRouter(prefix="/api/events", tags=["events"])


def _find_flight(db: Session, trip: Trip, flight_number: str) -> Flight | None:
    wanted = flight_number.upper().replace(" ", "")
    for flight in sorted(trip.flights, key=lambda f: f.sequence):
        if f"{flight.carrier}{flight.flight_number}".upper() == wanted:
            return flight
    return None


def ingest(
    db: Session,
    payload: FlightStatusEvent,
    background: BackgroundTasks,
    *,
    start_recovery: bool = True,
) -> dict:
    trip = db.query(Trip).filter(Trip.code == payload.trip_code).one_or_none()
    if trip is None:
        raise HTTPException(status_code=404, detail=f"Trip {payload.trip_code} not found")
    flight = _find_flight(db, trip, payload.flight_number)
    if flight is None:
        raise HTTPException(
            status_code=404, detail=f"Flight {payload.flight_number} is not on trip {trip.code}"
        )

    # Feed-level de-duplication: identical payloads are swallowed before any
    # state changes, so a redelivered message cannot start a second recovery.
    feed_key = idempotency.make_key(
        "feed",
        trip.code,
        payload.flight_number,
        payload.event_id
        or f"{payload.status}|{payload.estimated_departure}|{payload.estimated_arrival}",
    )
    first_delivery = idempotency.claim(db, feed_key, scope="flight-status")
    db.commit()

    if not first_delivery:
        audit(
            db,
            action="event.duplicate_ignored",
            trip_id=trip.id,
            actor="feed",
            entity_type="flight",
            entity_id=flight.id,
            data={"idempotency_key": feed_key, "flight": payload.flight_number},
        )
        db.commit()
        bus.publish(
            trip.code,
            "event.duplicate",
            {"flight": payload.flight_number, "idempotency_key": feed_key},
        )
        return {"accepted": True, "duplicate": True, "disruption": None, "run": None}

    apply_status_update(
        flight,
        status=payload.status,
        estimated_departure=payload.estimated_departure,
        estimated_arrival=payload.estimated_arrival,
    )
    db.commit()
    audit(
        db,
        action="event.status_applied",
        trip_id=trip.id,
        actor="feed",
        entity_type="flight",
        entity_id=flight.id,
        data={
            "flight": payload.flight_number,
            "status": flight.status,
            "estimated_arrival": str(flight.estimated_arrival),
            "marker": marker_for(flight),
            "source": payload.source,
        },
    )
    db.commit()
    bus.publish(trip.code, "flight.updated", trip_json(trip))

    rules = PolicyRules.from_model(trip.policy)
    detections = scan_trip(
        db, trip, rules=rules, delay_threshold_minutes=settings.delay_disruption_threshold_minutes
    )
    if not detections:
        return {"accepted": True, "duplicate": False, "disruption": None, "run": None}

    primary, others = detections[0], detections[1:]
    event, created = record_disruption(db, trip, primary, source=payload.source, others=others)
    db.commit()

    if not created:
        # The operational picture has not changed since the last event for this
        # flight, so the existing disruption stands and no new recovery starts.
        bus.publish(trip.code, "disruption.duplicate", event_json(event))
        return {"accepted": True, "duplicate": True, "disruption": event_json(event), "run": None}

    bus.publish(trip.code, "disruption.detected", event_json(event))
    audit(
        db,
        action="disruption.detected",
        trip_id=trip.id,
        actor="detector",
        entity_type="disruption_event",
        entity_id=event.id,
        data={"type": event.type, "headline": event.headline, "event_key": event.event_key},
    )
    db.commit()

    subject, body = TemplateWriter().compose_notification(
        {
            "outcome": "DETECTED",
            "traveller_name": trip.traveller.full_name,
            "disruption_type": event.type,
            "flight_label": f"{flight.carrier}{flight.flight_number}",
            "headline": event.headline,
        }
    )
    notice = Notification(
        trip_id=trip.id,
        run_id=None,
        channel="in_app",
        recipient=trip.traveller.email,
        subject=subject,
        body=body,
        status="SENT",
        generated_by="template",
    )
    db.add(notice)
    db.commit()
    bus.publish(
        trip.code,
        "notification.sent",
        {"notification_id": notice.id, "subject": subject, "body": body},
    )

    run, run_created = create_run(db, trip, event)
    if run_created and start_recovery:
        background.add_task(execute_run, run.id)
    return {
        "accepted": True,
        "duplicate": False,
        "disruption": event_json(event),
        "run": run_json(run, include_steps=False),
        "recovery_started": run_created and start_recovery,
        "awaiting_user_action": run_created and not start_recovery,
    }


@router.post("/flight-status")
def flight_status(
    payload: FlightStatusEvent,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict:
    return ingest(db, payload, background)
