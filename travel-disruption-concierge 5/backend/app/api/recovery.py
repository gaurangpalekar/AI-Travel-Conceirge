from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.orchestrator import approve_run, audit, execute_run, retry_hotel
from app.db import get_db
from app.models import Booking, Notification, OfferRecord, RecoveryRun, RunState
from app.schemas import ApprovalRequest
from app.serializers import booking_json, notification_json, offer_json, run_json

router = APIRouter(prefix="/api/recovery", tags=["recovery"])

UNAVAILABLE_OUTCOMES = {
    "REVALIDATION_ERROR",
    "REVALIDATION_FAILED",
    "PRICE_MOVED",
    "POLICY_FAILED_AFTER_REPRICE",
    "BOOKING_FAILED",
}


def _get_run(db: Session, run_id: str) -> RecoveryRun:
    run = db.get(RecoveryRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Recovery run {run_id} not found")
    return run


def _unique_offer_records(records: list[OfferRecord]) -> list[OfferRecord]:
    """Keep one card per provider offer when a recovery analysis is retried."""
    unique: list[OfferRecord] = []
    seen: set[str] = set()
    for record in records:
        if record.offer_id in seen:
            continue
        seen.add(record.offer_id)
        unique.append(record)
    return unique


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
    records = _unique_offer_records(records)
    bookable_records = [
        record
        for record in records
        if record.valid and record.outcome not in UNAVAILABLE_OUTCOMES
    ]
    valid = [offer_json(r) for r in bookable_records]
    rejected = [offer_json(r) for r in records if not r.valid]
    top_options = valid[:top]
    if top_options and not any(
        option.get("breakdown", {}).get("agent_recommended") for option in top_options
    ):
        top_options[0]["breakdown"] = {
            **top_options[0].get("breakdown", {}),
            "agent_recommended": True,
        }
    return {
        "run_id": run.id,
        "selected_offer_id": run.selected_offer_id,
        "counts": {"searched": len(records), "valid": len(valid), "rejected": len(rejected)},
        "top": top_options,
        "valid": valid,
        "rejected": rejected,
    }


@router.post("/runs/{run_id}/start")
def start_recovery(
    run_id: str, background: BackgroundTasks, db: Session = Depends(get_db)
) -> dict:
    run = _get_run(db, run_id)
    if run.state != RunState.DETECTED.value:
        return {"run_id": run.id, "started": False, "state": run.state}
    audit(
        db,
        action="run.start_requested",
        trip_id=run.trip_id,
        run_id=run.id,
        actor="traveller",
        data={},
    )
    db.commit()
    background.add_task(execute_run, run.id)
    return {"run_id": run.id, "started": True, "state": run.state}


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
    chosen_offer_id = payload.offer_id or run.selected_offer_id
    bookable = _unique_offer_records(
        db.query(OfferRecord)
        .filter(OfferRecord.run_id == run.id, OfferRecord.valid.is_(True))
        .order_by(OfferRecord.rank, OfferRecord.offer_id)
        .all()
    )
    allowed = [
        record for record in bookable if record.outcome not in UNAVAILABLE_OUTCOMES
    ][:3]
    chosen = next((record for record in allowed if record.offer_id == chosen_offer_id), None)
    if chosen is None:
        raise HTTPException(
            status_code=422,
            detail="Choose one of the three policy-valid options shown for this recovery.",
        )
    run.selected_offer_id = chosen.offer_id
    run.failure_reason = ""
    audit(
        db,
        action="run.approval_received",
        trip_id=run.trip_id,
        run_id=run.id,
        actor=payload.approved_by,
        data={"note": payload.note, "offer_id": chosen.offer_id, "rank": chosen.rank},
    )
    db.commit()
    background.add_task(approve_run, run.id)
    return {
        "run_id": run.id,
        "offer_id": chosen.offer_id,
        "status": "booking request accepted",
        "resuming": True,
    }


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
