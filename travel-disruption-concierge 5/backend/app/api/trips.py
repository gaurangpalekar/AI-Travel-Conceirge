from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.core.detection import scan_trip
from app.core.policy import PolicyRules
from app.core.timing import assess_connection, as_utc
from app.db import get_db
from app.bus import bus
from app.core.orchestrator import audit
from app.models import DisruptionEvent, FlightStatus, RecoveryRun, Traveller, Trip
from app.schemas import TravellerUpdate
from app.serializers import event_json, policy_json, run_json, trip_json

router = APIRouter(prefix="/api/trips", tags=["trips"])


def get_trip(code: str, db: Session) -> Trip:
    trip = db.query(Trip).filter(Trip.code == code).one_or_none()
    if trip is None:
        raise HTTPException(status_code=404, detail=f"Trip {code} not found")
    return trip


@router.get("")
def list_trips(traveller_id: str | None = None, db: Session = Depends(get_db)) -> dict:
    query = db.query(Trip)
    if traveller_id:
        query = query.filter(Trip.traveller_id == traveller_id)
    trips = query.order_by(Trip.created_at).all()
    payload = []
    for trip in trips:
        data = trip_json(trip)
        latest = (
            db.query(RecoveryRun)
            .filter(RecoveryRun.trip_id == trip.id)
            .order_by(RecoveryRun.started_at.desc())
            .first()
        )
        data["active_run"] = run_json(latest, include_steps=False) if latest else None
        data["open_disruptions"] = (
            db.query(DisruptionEvent)
            .filter(DisruptionEvent.trip_id == trip.id, DisruptionEvent.acknowledged.is_(False))
            .count()
        )
        payload.append(data)
    return {"trips": payload}


@router.get("/profiles/list")
def list_travellers(db: Session = Depends(get_db)) -> dict:
    rows = db.query(Traveller).order_by(Traveller.full_name).all()
    return {
        "travellers": [
            {
                "id": row.id,
                "full_name": row.full_name,
                "email": row.email,
                "phone": row.phone,
                "loyalty_tier": row.loyalty_tier,
                "trip_count": len(row.trips),
            }
            for row in rows
        ]
    }


@router.get("/{code}")
def trip_detail(code: str, db: Session = Depends(get_db)) -> dict:
    trip = get_trip(code, db)
    data = trip_json(trip, deep=True)
    data["connections"] = connection_report(trip)
    data["disruptions"] = [
        event_json(e)
        for e in db.query(DisruptionEvent)
        .filter(DisruptionEvent.trip_id == trip.id)
        .order_by(DisruptionEvent.detected_at.desc())
        .all()
    ]
    runs = (
        db.query(RecoveryRun)
        .filter(RecoveryRun.trip_id == trip.id)
        .order_by(RecoveryRun.started_at.desc())
        .all()
    )
    data["runs"] = [run_json(r, include_steps=False) for r in runs]
    data["latest_run"] = run_json(runs[0], include_offers=True) if runs else None
    return data


@router.put("/{code}/traveller")
def update_traveller(
    code: str, payload: TravellerUpdate, db: Session = Depends(get_db)
) -> dict:
    trip = get_trip(code, db)
    changes = payload.model_dump(exclude_none=True)
    before = {
        "full_name": trip.traveller.full_name,
        "email": trip.traveller.email,
        "phone": trip.traveller.phone,
    }
    for field, value in changes.items():
        setattr(trip.traveller, field, value.strip() if isinstance(value, str) else value)
    db.commit()
    result = {
        "id": trip.traveller.id,
        "full_name": trip.traveller.full_name,
        "email": trip.traveller.email,
        "phone": trip.traveller.phone,
        "loyalty_tier": trip.traveller.loyalty_tier,
    }
    if changes:
        audit(
            db,
            action="traveller.updated",
            trip_id=trip.id,
            actor="traveller",
            entity_type="traveller",
            entity_id=trip.traveller.id,
            data={"before": before, "after": result},
        )
        db.commit()
        bus.publish(trip.code, "traveller.updated", result)
    return result


@router.get("/{code}/policy")
def get_policy(code: str, db: Session = Depends(get_db)) -> dict:
    trip = get_trip(code, db)
    return policy_json(trip.policy)


@router.get("/{code}/connections")
def get_connections(code: str, db: Session = Depends(get_db)) -> dict:
    trip = get_trip(code, db)
    return {"connections": connection_report(trip)}


@router.get("/{code}/detections")
def get_detections(code: str, db: Session = Depends(get_db)) -> dict:
    """Dry-run the detector without writing anything - useful for debugging rules."""
    trip = get_trip(code, db)
    rules = PolicyRules.from_model(trip.policy)
    detections = scan_trip(
        db, trip, rules=rules, delay_threshold_minutes=settings.delay_disruption_threshold_minutes
    )
    return {
        "detections": [
            {
                "type": d.type,
                "severity": d.severity,
                "headline": d.headline,
                "flight_id": d.flight_id,
                "detail": d.detail,
            }
            for d in detections
        ]
    }


def connection_report(trip: Trip) -> list[dict]:
    rules = PolicyRules.from_model(trip.policy)
    legs = [
        f
        for f in sorted(trip.flights, key=lambda f: f.sequence)
        if f.status != FlightStatus.REBOOKED.value
    ]
    report = []
    for inbound, outbound in zip(legs, legs[1:]):
        assessment = assess_connection(
            arrival=inbound.estimated_arrival,
            departure=outbound.estimated_departure,
            arrival_airport=inbound.destination,
            departure_airport=outbound.origin,
            arrival_terminal=inbound.destination_terminal,
            departure_terminal=outbound.origin_terminal,
            minimum_connection_minutes=rules.minimum_connection_minutes,
            safety_buffer_minutes=rules.safety_buffer_minutes,
        )
        report.append(
            {
                "inbound": f"{inbound.carrier}{inbound.flight_number}",
                "outbound": f"{outbound.carrier}{outbound.flight_number}",
                "airport": inbound.destination,
                "scheduled_arrival": as_utc(inbound.scheduled_arrival).isoformat(),
                "estimated_arrival": as_utc(inbound.estimated_arrival).isoformat(),
                **assessment.to_dict(),
            }
        )
    return report
