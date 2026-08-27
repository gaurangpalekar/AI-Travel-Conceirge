from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.orchestrator import approve_run, audit, execute_run, retry_hotel
from app.db import get_db
from app.models import Booking, Notification, OfferRecord, RecoveryRun, RunState
from app.schemas import ApprovalRequest
from app.serializers import booking_json, notification_json, offer_json, run_json

router = APIRouter(prefix="/api/recovery", tags=["recovery"])


def _get_run(db: Session, run_id: str) -> RecoveryRun:
    run = db.get(RecoveryRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Recovery run {run_id} not found")
    return run


@router.get("/runs")
def list_runs(trip_id: str | None = None, limit: int = 50, db: Session = Depends(get_db)) -> dict:
    query = db.query(RecoveryRun)
    if trip_id:
        query = query.filter(RecoveryRun.trip_id == trip_id)
    runs = query.order_by(RecoveryRun.started_at.desc()).limit(limit).all()
    return {"runs": [run_json(r, include_steps=False) for r in runs]}


@router.get("/runs/{run_id}")
def run_detail(run_id: str, db: Session = Depends(get_db)) -> dict:
    run = _get_run(db, run_id)
    data = run_json(run, include_offers=True)
    data["bookings"] = [
        booking_json(b)
        for b in db.query(Booking).filter(Booking.run_id == run.id).order_by(Booking.created_at).all()
    ]
    data["notifications"] = [
        notification_json(n)
        for n in db.query(Notification)
        .filter(Notification.run_id == run.id)
        .order_by(Notification.created_at)
        .all()
    ]
    return data


@router.get("/runs/{run_id}/offers")
def run_offers(run_id: str, top: int = 3, db: Session = Depends(get_db)) -> dict:
    run = _get_run(db, run_id)
    records = (
        db.query(OfferRecord)
        .filter(OfferRecord.run_id == run.id)
        .order_by(OfferRecord.rank, OfferRecord.offer_id)
        .all()
    )
    valid = [offer_json(r) for r in records if r.valid]
    rejected = [offer_json(r) for r in records if not r.valid]
    return {
        "run_id": run.id,
        "selected_offer_id": run.selected_offer_id,
        "counts": {"searched": len(records), "valid": len(valid), "rejected": len(rejected)},
        "top": valid[:top],
        "valid": valid,
        "rejected": rejected,
    }


@router.post("/runs/{run_id}/start")
def start(
    run_id: str,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict:
    """Traveller consent: begin the recovery that detection has been holding."""
    run = _get_run(db, run_id)
    if run.state != RunState.DETECTED.value:
        raise HTTPException(
            status_code=409,
            detail=f"Run is already {run.state}; it cannot be started again.",
        )
    audit(
        db,
        action="recovery.consent_given",
        trip_id=run.trip_id,
        run_id=run.id,
        actor="traveller",
        entity_type="recovery_run",
        entity_id=run.id,
        data={},
    )
    db.commit()
    background.add_task(execute_run, run.id)
    return {"run_id": run.id, "started": True}


@router.post("/runs/{run_id}/approve")
def approve(
    run_id: str,
    payload: ApprovalRequest,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict:
    run = _get_run(db, run_id)
    if run.state != RunState.AWAITING_APPROVAL.value:
        raise HTTPException(
            status_code=409, detail=f"Run is {run.state}, nothing is waiting for approval."
        )
    audit(
        db,
        action="run.approval_received",
        trip_id=run.trip_id,
        run_id=run.id,
        actor=payload.approved_by,
        data={"note": payload.note},
    )
    db.commit()
    background.add_task(approve_run, run.id)
    return {"run_id": run.id, "status": "approval accepted", "resuming": True}


@router.post("/runs/{run_id}/retry-hotel")
def retry_hotel_endpoint(
    run_id: str, background: BackgroundTasks, db: Session = Depends(get_db)
) -> dict:
    run = _get_run(db, run_id)
    if run.state != RunState.PARTIAL_SUCCESS.value:
        raise HTTPException(
            status_code=409, detail=f"Run is {run.state}; only PARTIAL_SUCCESS runs can retry."
        )
    background.add_task(retry_hotel, run.id)
    return {"run_id": run.id, "status": "hotel update retrying"}
