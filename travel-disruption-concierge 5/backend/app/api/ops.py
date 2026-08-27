from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.timing import as_utc
from app.db import get_db
from app.models import (
    AuditLog,
    Booking,
    DisruptionEvent,
    Flight,
    Notification,
    OfferRecord,
    RecoveryRun,
    RunState,
    Trip,
    Traveller,
)
from app.providers.registry import provider_summary
from app.serializers import notification_json

router = APIRouter(prefix="/api", tags=["ops"])

SUCCESS_STATES = {RunState.COMPLETED.value}
PARTIAL_STATES = {RunState.PARTIAL_SUCCESS.value}
FAILED_STATES = {RunState.FAILED.value, RunState.FAILED_NO_OPTIONS.value}


def _scope(db: Session, traveller_id: str | None) -> tuple[list[str] | None, list[str] | None]:
    if not traveller_id:
        return None, None
    trip_ids = [
        row[0] for row in db.query(Trip.id).filter(Trip.traveller_id == traveller_id).all()
    ]
    run_ids = [
        row[0] for row in db.query(RecoveryRun.id).filter(RecoveryRun.trip_id.in_(trip_ids)).all()
    ] if trip_ids else []
    return trip_ids, run_ids


@router.get("/metrics")
def metrics(traveller_id: str | None = None, db: Session = Depends(get_db)) -> dict:
    trip_ids, run_ids = _scope(db, traveller_id)
    runs_query = db.query(RecoveryRun)
    if trip_ids is not None:
        runs_query = runs_query.filter(RecoveryRun.trip_id.in_(trip_ids))
    runs = runs_query.all()
    finished = [r for r in runs if r.ended_at is not None]
    durations = [
        (as_utc(r.ended_at) - as_utc(r.started_at)).total_seconds() for r in finished
    ]
    detection_lags = []
    for run in finished:
        event = db.get(DisruptionEvent, run.disruption_event_id)
        if event:
            detection_lags.append(
                (as_utc(run.started_at) - as_utc(event.detected_at)).total_seconds()
            )

    completed = [r for r in runs if r.state in SUCCESS_STATES]
    partial = [r for r in runs if r.state in PARTIAL_STATES]
    failed = [r for r in runs if r.state in FAILED_STATES]
    in_flight = [r for r in runs if r.ended_at is None]

    offers_query = db.query(OfferRecord)
    bookings_query = db.query(Booking)
    if run_ids is not None:
        offers_query = offers_query.filter(OfferRecord.run_id.in_(run_ids))
        bookings_query = bookings_query.filter(Booking.trip_id.in_(trip_ids or []))
    offers_rows = offers_query.all()
    booking_rows = bookings_query.all()
    offers_total = len(offers_rows)
    offers_valid = len([row for row in offers_rows if row.valid])
    bookings_ok = len([row for row in booking_rows if row.status == "CONFIRMED"])
    bookings_failed = len([row for row in booking_rows if row.status == "FAILED"])

    rejection_reasons: dict[str, int] = {}
    for record in [row for row in offers_rows if not row.valid]:
        for rejection in record.rejections or []:
            code = rejection.get("code", "UNKNOWN")
            rejection_reasons[code] = rejection_reasons.get(code, 0) + 1

    auto_booked = len([r for r in runs if r.selected_offer_id and r.attempts > 0])
    trip_rows = (
        db.query(Trip).filter(Trip.id.in_(trip_ids)).all()
        if trip_ids is not None
        else db.query(Trip).all()
    )
    event_rows = (
        db.query(DisruptionEvent).filter(DisruptionEvent.trip_id.in_(trip_ids)).all()
        if trip_ids is not None
        else db.query(DisruptionEvent).all()
    )
    note_rows = (
        db.query(Notification).filter(Notification.trip_id.in_(trip_ids)).all()
        if trip_ids is not None
        else db.query(Notification).all()
    )
    trip_statuses = {
        status: len([trip for trip in trip_rows if trip.status == status])
        for status in {trip.status for trip in trip_rows}
    }
    disruption_types = {
        dtype: len([event for event in event_rows if event.type == dtype])
        for dtype in {event.type for event in event_rows}
    }

    return {
        "providers": provider_summary(),
        "trips": {
            "total": len(trip_ids) if trip_ids is not None else db.query(func.count(Trip.id)).scalar() or 0,
            "by_status": trip_statuses,
        },
        "disruptions": {
            "total": len(event_rows),
            "by_type": disruption_types,
        },
        "runs": {
            "total": len(runs),
            "completed": len(completed),
            "partial_success": len(partial),
            "failed": len(failed),
            "in_flight": len(in_flight),
            "success_rate_pct": round(100 * len(completed) / len(runs), 1) if runs else 0.0,
            "auto_rebooked": auto_booked,
            "avg_duration_seconds": round(sum(durations) / len(durations), 2) if durations else 0.0,
            "p95_duration_seconds": round(sorted(durations)[int(0.95 * (len(durations) - 1))], 2)
            if durations
            else 0.0,
            "avg_detection_to_recovery_seconds": round(
                sum(detection_lags) / len(detection_lags), 2
            )
            if detection_lags
            else 0.0,
        },
        "offers": {
            "evaluated": offers_total,
            "policy_valid": offers_valid,
            "policy_rejected": offers_total - offers_valid,
            "rejection_reasons": dict(sorted(rejection_reasons.items(), key=lambda kv: -kv[1])),
        },
        "bookings": {
            "confirmed": bookings_ok,
            "failed": bookings_failed,
            "retry_rate_pct": round(100 * bookings_failed / (bookings_ok + bookings_failed), 1)
            if (bookings_ok + bookings_failed)
            else 0.0,
        },
        "notifications": {
            "sent": len([note for note in note_rows if note.status == "SENT"]),
            "failed": len([note for note in note_rows if note.status != "SENT"]),
        },
        "audit_entries": (
            db.query(func.count(AuditLog.id))
            .filter(AuditLog.trip_id.in_(trip_ids))
            .scalar()
            if trip_ids is not None
            else db.query(func.count(AuditLog.id)).scalar() or 0
        ),
    }


@router.get("/metrics/business")
def business_metrics(
    days: int = 14, traveller_id: str | None = None, db: Session = Depends(get_db)
) -> dict:
    """Passenger, automation and cost measures used by the staff overview."""
    days = max(1, min(days, 90))
    now = datetime.now(tz=timezone.utc)
    start = now - timedelta(days=days - 1)
    trip_ids, run_ids = _scope(db, traveller_id)
    all_runs = db.query(RecoveryRun).filter(
        RecoveryRun.trip_id.in_(trip_ids)
    ).all() if trip_ids is not None else db.query(RecoveryRun).all()
    finished = [run for run in all_runs if run.ended_at is not None]
    completed = [run for run in finished if run.state == RunState.COMPLETED.value]
    partial = [run for run in finished if run.state == RunState.PARTIAL_SUCCESS.value]
    failed = [run for run in finished if run.state in FAILED_STATES]

    approval_run_ids = {
        row[0]
        for row in db.query(AuditLog.run_id)
        .filter(AuditLog.action == "run.approval_received", AuditLog.run_id.is_not(None))
        .all()
    }
    human_touched_runs = [
        run
        for run in finished
        if run.id in approval_run_ids or bool(run.manual_actions) or run.state in FAILED_STATES
    ]
    human_touched_ids = {run.id for run in human_touched_runs}
    hands_off = [run for run in finished if run.id not in human_touched_ids]

    durations = [
        max(0.0, (as_utc(run.ended_at) - as_utc(run.started_at)).total_seconds())
        for run in finished
    ]
    confirmed_query = db.query(Booking).filter(Booking.status == "CONFIRMED")
    if trip_ids is not None:
        confirmed_query = confirmed_query.filter(Booking.trip_id.in_(trip_ids))
    confirmed = confirmed_query.all()
    total_spend = sum(float(booking.price or 0) for booking in confirmed)
    currency = confirmed[0].currency if confirmed else "INR"

    events = db.query(DisruptionEvent).filter(
        DisruptionEvent.trip_id.in_(trip_ids)
    ).all() if trip_ids is not None else db.query(DisruptionEvent).all()
    recent_events = [event for event in events if as_utc(event.detected_at) >= as_utc(start)]
    recovered_by_day: dict[str, int] = {}
    for run in finished:
        if as_utc(run.ended_at) >= as_utc(start):
            key = as_utc(run.ended_at).date().isoformat()
            recovered_by_day[key] = recovered_by_day.get(key, 0) + 1
    disrupted_by_day: dict[str, int] = {}
    for event in recent_events:
        key = as_utc(event.detected_at).date().isoformat()
        disrupted_by_day[key] = disrupted_by_day.get(key, 0) + 1
    series = []
    for offset in range(days):
        key = (start.date() + timedelta(days=offset)).isoformat()
        series.append(
            {
                "date": key,
                "disruptions": disrupted_by_day.get(key, 0),
                "recovered": recovered_by_day.get(key, 0),
            }
        )

    rejection_reasons: dict[str, int] = {}
    offers = db.query(OfferRecord).filter(
        OfferRecord.run_id.in_(run_ids)
    ).all() if run_ids is not None else db.query(OfferRecord).all()
    for record in offers:
        for rejection in record.rejections or []:
            code = rejection.get("code", "UNKNOWN")
            rejection_reasons[code] = rejection_reasons.get(code, 0) + 1

    baseline_minutes = 25
    saved_minutes = len(hands_off) * baseline_minutes
    scoped_trip_count = (
        len(trip_ids) if trip_ids is not None else db.query(func.count(Trip.id)).scalar() or 0
    )
    scoped_traveller_count = (
        1 if traveller_id else db.query(func.count(Traveller.id)).scalar() or 0
    )
    return {
        "generated_at": now.isoformat(),
        "window_days": days,
        "adoption": {
            "travellers": 1 if traveller_id else db.query(func.count(Traveller.id)).scalar() or 0,
            "trips": len(trip_ids) if trip_ids is not None else db.query(func.count(Trip.id)).scalar() or 0,
            "flights_monitored": db.query(func.count(Flight.id)).filter(
                Flight.trip_id.in_(trip_ids)
            ).scalar() if trip_ids is not None else db.query(func.count(Flight.id)).scalar() or 0,
            "trips_per_traveller": round(scoped_trip_count / max(1, scoped_traveller_count), 1),
        },
        "automation": {
            "runs_finished": len(finished),
            "hands_off": len(hands_off),
            "human_touched": len(human_touched_runs),
            "automation_rate_pct": round(100 * len(hands_off) / len(finished), 1)
            if finished
            else 0.0,
            "completed": len(completed),
            "partial": len(partial),
            "failed": len(failed),
        },
        "effort": {
            "manual_baseline_minutes": baseline_minutes,
            "agent_minutes_saved": saved_minutes,
            "agent_hours_saved": round(saved_minutes / 60, 1),
            "machine_minutes_spent": round(sum(durations) / 60, 1),
            "mean_recovery_seconds": round(sum(durations) / len(durations), 1)
            if durations
            else 0.0,
        },
        "spend": {
            "currency": currency,
            "rebooking_spend": round(total_spend, 2),
            "bookings_confirmed": len(confirmed),
            "average_fare": round(total_spend / len(confirmed), 2) if confirmed else 0.0,
        },
        "demand": {
            "disruptions_total": len(events),
            "disruptions_in_window": len(recent_events),
            "by_type": {
                dtype: len([event for event in events if event.type == dtype])
                for dtype in {event.type for event in events}
            },
            "series": series,
        },
        "strain": {
            "rejection_reasons": dict(
                sorted(rejection_reasons.items(), key=lambda item: -item[1])
            ),
            "offers_evaluated": len(offers),
            "notifications_sent": len(
                [
                    note
                    for note in (
                        db.query(Notification)
                        .filter(Notification.trip_id.in_(trip_ids))
                        .all()
                        if trip_ids is not None
                        else db.query(Notification).all()
                    )
                    if note.status == "SENT"
                ]
            ),
        },
    }


@router.get("/audit")
def audit_log(
    trip_id: str | None = None,
    run_id: str | None = None,
    action: str | None = None,
    limit: int = 200,
    traveller_id: str | None = None,
    db: Session = Depends(get_db),
) -> dict:
    query = db.query(AuditLog)
    if traveller_id:
        trip_ids, _ = _scope(db, traveller_id)
        query = query.filter(AuditLog.trip_id.in_(trip_ids or []))
    if trip_id:
        query = query.filter(AuditLog.trip_id == trip_id)
    if run_id:
        query = query.filter(AuditLog.run_id == run_id)
    if action:
        query = query.filter(AuditLog.action.like(f"%{action}%"))
    rows = query.order_by(AuditLog.created_at.desc()).limit(min(limit, 1000)).all()
    return {
        "entries": [
            {
                "id": r.id,
                "created_at": as_utc(r.created_at).astimezone(timezone.utc).isoformat(),
                "trip_id": r.trip_id,
                "run_id": r.run_id,
                "correlation_id": r.correlation_id,
                "actor": r.actor,
                "action": r.action,
                "entity_type": r.entity_type,
                "entity_id": r.entity_id,
                "data": r.data,
            }
            for r in rows
        ]
    }


@router.get("/notifications")
def notifications(
    trip_id: str | None = None, traveller_id: str | None = None,
    limit: int = 50, db: Session = Depends(get_db)
) -> dict:
    query = db.query(Notification)
    if traveller_id:
        trip_ids, _ = _scope(db, traveller_id)
        query = query.filter(Notification.trip_id.in_(trip_ids or []))
    if trip_id:
        query = query.filter(Notification.trip_id == trip_id)
    rows = query.order_by(Notification.created_at.desc()).limit(limit).all()
    return {"notifications": [notification_json(n) for n in rows]}
