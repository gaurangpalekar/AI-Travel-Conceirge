from __future__ import annotations

from datetime import timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.timing import as_utc
from app.db import get_db
from app.models import (
    AuditLog,
    Booking,
    DisruptionEvent,
    Notification,
    OfferRecord,
    RecoveryRun,
    RunState,
    Trip,
)
from app.providers.registry import provider_summary
from app.serializers import notification_json

router = APIRouter(prefix="/api", tags=["ops"])

SUCCESS_STATES = {RunState.COMPLETED.value}
PARTIAL_STATES = {RunState.PARTIAL_SUCCESS.value}
FAILED_STATES = {RunState.FAILED.value, RunState.FAILED_NO_OPTIONS.value}


@router.get("/metrics")
def metrics(db: Session = Depends(get_db)) -> dict:
    runs = db.query(RecoveryRun).all()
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

    offers_total = db.query(func.count(OfferRecord.id)).scalar() or 0
    offers_valid = db.query(func.count(OfferRecord.id)).filter(OfferRecord.valid.is_(True)).scalar() or 0
    bookings_ok = db.query(func.count(Booking.id)).filter(Booking.status == "CONFIRMED").scalar() or 0
    bookings_failed = db.query(func.count(Booking.id)).filter(Booking.status == "FAILED").scalar() or 0

    rejection_reasons: dict[str, int] = {}
    for record in db.query(OfferRecord).filter(OfferRecord.valid.is_(False)).all():
        for rejection in record.rejections or []:
            code = rejection.get("code", "UNKNOWN")
            rejection_reasons[code] = rejection_reasons.get(code, 0) + 1

    auto_booked = len([r for r in runs if r.selected_offer_id and r.attempts > 0])

    return {
        "providers": provider_summary(),
        "trips": {
            "total": db.query(func.count(Trip.id)).scalar() or 0,
            "by_status": {
                status: count
                for status, count in db.query(Trip.status, func.count(Trip.id))
                .group_by(Trip.status)
                .all()
            },
        },
        "disruptions": {
            "total": db.query(func.count(DisruptionEvent.id)).scalar() or 0,
            "by_type": {
                dtype: count
                for dtype, count in db.query(DisruptionEvent.type, func.count(DisruptionEvent.id))
                .group_by(DisruptionEvent.type)
                .all()
            },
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
            "sent": db.query(func.count(Notification.id))
            .filter(Notification.status == "SENT")
            .scalar()
            or 0,
            "failed": db.query(func.count(Notification.id))
            .filter(Notification.status != "SENT")
            .scalar()
            or 0,
        },
        "audit_entries": db.query(func.count(AuditLog.id)).scalar() or 0,
    }


@router.get("/audit")
def audit_log(
    trip_id: str | None = None,
    run_id: str | None = None,
    action: str | None = None,
    limit: int = 200,
    db: Session = Depends(get_db),
) -> dict:
    query = db.query(AuditLog)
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
def notifications(trip_id: str | None = None, limit: int = 50, db: Session = Depends(get_db)) -> dict:
    query = db.query(Notification)
    if trip_id:
        query = query.filter(Notification.trip_id == trip_id)
    rows = query.order_by(Notification.created_at.desc()).limit(limit).all()
    return {"notifications": [notification_json(n) for n in rows]}
