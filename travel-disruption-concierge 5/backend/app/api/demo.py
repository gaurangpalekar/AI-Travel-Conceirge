from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.events import ingest
from app.bus import bus
from app.core.orchestrator import audit
from app.core.timing import as_utc
from app.db import get_db
from app.models import DemoConfig, FlightStatus, RecoveryRun, ScenarioExecution, Trip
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


@router.get("/history")
def scenario_history(
    limit: int = 100, traveller_id: str | None = None, db: Session = Depends(get_db)
) -> dict:
    query = db.query(ScenarioExecution)
    if traveller_id:
        trip_codes = db.query(Trip.code).filter(Trip.traveller_id == traveller_id)
        query = query.filter(ScenarioExecution.trip_code.in_(trip_codes))
    rows = (
        query
        .order_by(ScenarioExecution.created_at.desc())
        .limit(min(max(limit, 1), 500))
        .all()
    )
    history = []
    for row in rows:
        run = db.get(RecoveryRun, row.run_id) if row.run_id else None
        history.append(
            {
                "id": row.id,
                "scenario_key": row.scenario_key,
                "scenario_title": row.scenario_title,
                "trip_code": row.trip_code,
                "run_id": row.run_id,
                "disruption_event_id": row.disruption_event_id,
                "triggered_by": row.triggered_by,
                "duplicate_replayed": row.duplicate_replayed,
                "status": run.state if run else "RESET_OR_REMOVED",
                "created_at": row.created_at.isoformat(),
            }
        )
    return {"history": history}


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

    requested_trip = db.query(Trip).filter(Trip.code == payload.trip_code).one_or_none()
    if requested_trip is None:
        raise HTTPException(status_code=404, detail=f"Trip {payload.trip_code} not found")

    # A scenario is an isolated experiment. Clear prior operational state so
    # old feed fingerprints, disruptions and recovery runs cannot be reused,
    # while ScenarioExecution rows remain as the persistent experiment log.
    saved_config = _config_json(_config(db))
    existing_codes = [row[0] for row in db.query(Trip.code).all()]
    mock_flight.reset_ledger()
    mock_hotel.reset_ledger()
    notifications.reset_outbox()
    reseed(db)
    for code in set(existing_codes) | {DEMO_TRIP_CODE}:
        bus.clear(code)

    config = _config(db)
    for field, value in saved_config.items():
        setattr(config, field, value)
    for field, value in (scenario.get("config") or {}).items():
        setattr(config, field, value)

    trip = db.query(Trip).filter(Trip.code == payload.trip_code).one_or_none()
    if trip is None:
        raise HTTPException(
            status_code=422,
            detail=f"Trip {payload.trip_code} is not available in the seeded demo dataset",
        )
    # Demo disruptions always remain under human control: first expose the
    # disruption, then search and analyse, then wait before booking.
    trip.policy.require_traveller_consent = True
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
        data={
            "scenario": key,
            "flight": event.flight_number,
            "delay_minutes": delay,
            "isolated_reset": True,
        },
    )
    db.commit()

    # Demo scenarios deliberately stop after detection. The traveller or a
    # member of staff chooses when to invoke recovery and its AI agents.
    first = ingest(db, event, background, start_recovery=False)
    result = {"scenario": key, "fresh_demo_state": True, "first_delivery": first}

    if payload.replay_duplicate or scenario.get("replay_duplicate"):
        second = ingest(db, event, background, start_recovery=False)
        result["second_delivery"] = second

    disruption = first.get("disruption") or {}
    run = first.get("run") or {}
    execution = ScenarioExecution(
        scenario_key=key,
        scenario_title=scenario["title"],
        trip_code=trip.code,
        run_id=run.get("id"),
        disruption_event_id=disruption.get("id"),
        triggered_by="staff",
        duplicate_replayed=bool(payload.replay_duplicate or scenario.get("replay_duplicate")),
        request_data={
            "flight": event.flight_number,
            "status": event.status,
            "delay_minutes": delay,
            "config": scenario.get("config") or {},
        },
        result_data={
            "duplicate": first.get("duplicate", False),
            "awaiting_user_action": first.get("awaiting_user_action", False),
        },
    )
    db.add(execution)
    db.commit()
    result["scenario_execution_id"] = execution.id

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
