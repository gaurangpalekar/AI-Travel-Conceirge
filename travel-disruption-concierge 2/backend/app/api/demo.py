from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.events import ingest
from app.bus import bus
from app.core.orchestrator import audit
from app.core.timing import as_utc
from app.db import get_db
from app.models import DemoConfig, FlightStatus, Trip
from app.providers import mock_flight, mock_hotel, notifications
from app.schemas import DemoConfigUpdate, FlightStatusEvent, ScenarioRequest
from app.seed import DEMO_TRIP_CODE, reseed
from app.serializers import trip_json

router = APIRouter(prefix="/api/demo", tags=["demo"])

SCENARIOS = {
    "missed-connection": {
        "title": "Core demo: Mumbai to Delhi to London",
        "description": "Leg 1 lands 70 minutes late; the 60-minute connection at Delhi cannot hold.",
        "leg": 1,
        "delay_minutes": 70,
        "status": FlightStatus.DELAYED.value,
    },
    "major-delay": {
        "title": "Delay past the 120-minute threshold",
        "description": "Leg 1 is 190 minutes late, which trips the delay rule on its own.",
        "leg": 1,
        "delay_minutes": 190,
        "status": FlightStatus.DELAYED.value,
    },
    "cancellation": {
        "title": "Long-haul leg cancelled",
        "description": "The Delhi to London flight is cancelled outright.",
        "leg": 2,
        "delay_minutes": 0,
        "status": FlightStatus.CANCELLED.value,
    },
    "no-alternatives": {
        "title": "No valid alternatives",
        "description": "Same disruption, but the search returns nothing bookable.",
        "leg": 1,
        "delay_minutes": 70,
        "status": FlightStatus.DELAYED.value,
        "config": {"force_no_alternatives": True},
    },
    "hotel-failure": {
        "title": "Partial failure: flight confirmed, hotel rejected",
        "description": "Rebooking succeeds but the property refuses the late-arrival change.",
        "leg": 1,
        "delay_minutes": 70,
        "status": FlightStatus.DELAYED.value,
        "config": {"hotel_update_fails": True},
    },
    "booking-failure": {
        "title": "Booking failures with fallback",
        "description": "Ranks 1 and 2 fail at the airline; the engine falls through to rank 3.",
        "leg": 1,
        "delay_minutes": 70,
        "status": FlightStatus.DELAYED.value,
        "config": {"fail_revalidation_ranks": [], "fail_booking_ranks": [1, 2]},
    },
    "duplicate-event": {
        "title": "Duplicate feed delivery",
        "description": "The identical status update is delivered twice; only one recovery starts.",
        "leg": 1,
        "delay_minutes": 70,
        "status": FlightStatus.DELAYED.value,
        "replay_duplicate": True,
    },
}


def _config(db: Session) -> DemoConfig:
    config = db.get(DemoConfig, 1)
    if config is None:
        config = DemoConfig(id=1)
        db.add(config)
        db.commit()
    return config


def _config_json(config: DemoConfig) -> dict:
    return {
        "fail_revalidation_ranks": config.fail_revalidation_ranks or [],
        "fail_booking_ranks": config.fail_booking_ranks or [],
        "hotel_update_fails": config.hotel_update_fails,
        "notification_fails": config.notification_fails,
        "force_no_alternatives": config.force_no_alternatives,
        "latency_multiplier": config.latency_multiplier,
    }


@router.get("/scenarios")
def list_scenarios(db: Session = Depends(get_db)) -> dict:
    return {
        "scenarios": [
            {
                "key": key,
                "title": value["title"],
                "description": value["description"],
                "overrides": value.get("config", {}),
            }
            for key, value in SCENARIOS.items()
        ],
        "config": _config_json(_config(db)),
        "default_trip": DEMO_TRIP_CODE,
    }


@router.get("/config")
def read_config(db: Session = Depends(get_db)) -> dict:
    return _config_json(_config(db))


@router.put("/config")
def update_config(payload: DemoConfigUpdate, db: Session = Depends(get_db)) -> dict:
    config = _config(db)
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(config, field, value)
    db.commit()
    return _config_json(config)


@router.post("/scenario/{key}")
def run_scenario(
    key: str,
    payload: ScenarioRequest,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict:
    scenario = SCENARIOS.get(key)
    if scenario is None:
        raise HTTPException(status_code=404, detail=f"Unknown scenario '{key}'")

    trip = db.query(Trip).filter(Trip.code == payload.trip_code).one_or_none()
    if trip is None:
        raise HTTPException(status_code=404, detail=f"Trip {payload.trip_code} not found")

    config = _config(db)
    for field, value in (scenario.get("config") or {}).items():
        setattr(config, field, value)
    db.commit()

    legs = sorted([f for f in trip.flights if not f.is_replacement], key=lambda f: f.sequence)
    index = int(scenario["leg"]) - 1
    if index >= len(legs):
        raise HTTPException(status_code=422, detail="Scenario targets a leg this trip does not have")
    flight = legs[index]

    delay = int(scenario["delay_minutes"])
    event = FlightStatusEvent(
        trip_code=trip.code,
        flight_number=f"{flight.carrier}{flight.flight_number}",
        status=scenario["status"],
        estimated_departure=as_utc(flight.scheduled_departure) + timedelta(minutes=delay),
        estimated_arrival=as_utc(flight.scheduled_arrival) + timedelta(minutes=delay),
        source=f"demo:{key}",
    )

    audit(
        db,
        action="demo.scenario_triggered",
        trip_id=trip.id,
        actor="demo",
        data={"scenario": key, "flight": event.flight_number, "delay_minutes": delay},
    )
    db.commit()

    first = ingest(db, event, background)
    result = {"scenario": key, "first_delivery": first}

    if payload.replay_duplicate or scenario.get("replay_duplicate"):
        second = ingest(db, event, background)
        result["second_delivery"] = second

    return result


@router.post("/reset")
def reset(db: Session = Depends(get_db)) -> dict:
    mock_flight.reset_ledger()
    mock_hotel.reset_ledger()
    notifications.reset_outbox()
    trips = [t.code for t in db.query(Trip).all()]
    reseed(db)
    for code in set(trips) | {DEMO_TRIP_CODE}:
        bus.clear(code)
    trip = db.query(Trip).filter(Trip.code == DEMO_TRIP_CODE).one()
    bus.publish(trip.code, "demo.reset", {"trip_code": trip.code})
    return {"reset": True, "trip": trip_json(trip, deep=True)}


@router.get("/outbox")
def outbox() -> dict:
    """Everything the mock notification transport has 'delivered'."""
    return {"messages": notifications.outbox()}
