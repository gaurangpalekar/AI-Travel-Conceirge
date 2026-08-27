from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.bus import bus
from app.core.orchestrator import audit
from app.db import get_db
from app.models import Trip
from app.schemas import PolicyUpdate
from app.serializers import policy_json

router = APIRouter(prefix="/api/policy", tags=["policy"])

WEIGHT_FIELDS = ("weight_cost", "weight_arrival", "weight_stops", "weight_airline", "weight_risk")


@router.get("/{trip_code}")
def read_policy(trip_code: str, db: Session = Depends(get_db)) -> dict:
    trip = db.query(Trip).filter(Trip.code == trip_code).one_or_none()
    if trip is None:
        raise HTTPException(status_code=404, detail=f"Trip {trip_code} not found")
    return policy_json(trip.policy)


@router.put("/{trip_code}")
def update_policy(trip_code: str, payload: PolicyUpdate, db: Session = Depends(get_db)) -> dict:
    trip = db.query(Trip).filter(Trip.code == trip_code).one_or_none()
    if trip is None:
        raise HTTPException(status_code=404, detail=f"Trip {trip_code} not found")

    changes = payload.model_dump(exclude_none=True)
    if not changes:
        return policy_json(trip.policy)

    if changes.get("min_cabin") and changes["min_cabin"] not in {
        "ECONOMY",
        "PREMIUM_ECONOMY",
        "BUSINESS",
        "FIRST",
    }:
        raise HTTPException(status_code=422, detail="min_cabin is not a recognised cabin")

    before = policy_json(trip.policy)
    for field, value in changes.items():
        if field in {"preferred_airlines", "blocked_airlines"}:
            value = [str(v).upper() for v in value]
        setattr(trip.policy, field, value)

    weights = [getattr(trip.policy, f) for f in WEIGHT_FIELDS]
    total = round(sum(weights), 6)
    if total <= 0:
        raise HTTPException(status_code=422, detail="Ranking weights must sum to more than zero")
    if abs(total - 1.0) > 0.001:
        # Normalise so scores stay comparable between runs.
        for field in WEIGHT_FIELDS:
            setattr(trip.policy, field, round(getattr(trip.policy, field) / total, 6))

    db.commit()
    after = policy_json(trip.policy)
    audit(
        db,
        action="policy.updated",
        trip_id=trip.id,
        actor="user",
        entity_type="policy",
        entity_id=trip.policy.id,
        data={"before": before, "after": after},
    )
    db.commit()
    bus.publish(trip.code, "policy.updated", after)
    return after
