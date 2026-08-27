"""Read-only trip assistant.

The assistant selects a deterministic data tool, then asks Gemini to explain
that verified data. It has no mutation or provider-booking tools.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.core.timing import as_utc
from app.models import Booking, DisruptionEvent, OfferRecord, RecoveryRun, Trip
from app.serializers import booking_json, event_json, offer_json, policy_json, run_json

log = logging.getLogger(__name__)


@dataclass
class ChatReply:
    answer: str
    provider: str
    model: str
    used_fallback: bool
    tool_name: str
    tool_result: dict
    sources: list[dict]
    suggested_actions: list[dict]
    latency_ms: int
    error: str = ""


def _latest_run(db: Session, trip: Trip) -> RecoveryRun | None:
    return (
        db.query(RecoveryRun)
        .filter(RecoveryRun.trip_id == trip.id)
        .order_by(RecoveryRun.started_at.desc())
        .first()
    )


def _select_tool(question: str) -> str:
    text = question.lower()
    if any(word in text for word in ("hotel", "stay", "check-in", "check in")):
        return "get_hotel_status"
    if any(word in text for word in ("booked", "booking", "reference", "pnr", "confirmed")):
        return "get_booking_status"
    if any(word in text for word in ("option", "cheapest", "fastest", "recommend", "alternative", "policy")):
        return "compare_rebooking_options"
    if any(word in text for word in ("disrupt", "delay", "cancel", "miss", "connection", "why")):
        return "get_disruption_details"
    if any(word in text for word in ("itinerary", "flight", "depart", "arrive", "schedule")):
        return "get_current_itinerary"
    return "get_trip_summary"


def _tool_data(db: Session, trip: Trip, tool_name: str) -> tuple[dict, list[dict], list[dict]]:
    run = _latest_run(db, trip)
    if tool_name == "get_current_itinerary":
        flights = [
            {
                "id": f.id,
                "flight": f"{f.carrier}{f.flight_number}",
                "route": f"{f.origin}-{f.destination}",
                "departure_utc": as_utc(f.estimated_departure).isoformat(),
                "arrival_utc": as_utc(f.estimated_arrival).isoformat(),
                "status": f.status,
                "pnr": f.pnr,
                "replacement": f.is_replacement,
            }
            for f in sorted(trip.flights, key=lambda item: item.sequence)
            if f.status != "REBOOKED"
        ]
        return (
            {"trip_code": trip.code, "status": trip.status, "flights": flights},
            [{"type": "trip", "id": trip.id, "label": "Current itinerary"}],
            [{"label": "Open trip details", "action": "OPEN_TRIP"}],
        )
    if tool_name == "get_disruption_details":
        event = (
            db.query(DisruptionEvent)
            .filter(DisruptionEvent.trip_id == trip.id)
            .order_by(DisruptionEvent.detected_at.desc())
            .first()
        )
        data = event_json(event) if event else {"message": "No disruption has been recorded."}
        sources = [{"type": "disruption", "id": event.id, "label": event.headline}] if event else []
        return data, sources, [{"label": "View recovery", "action": "OPEN_RECOVERY"}]
    if tool_name == "compare_rebooking_options":
        records = []
        if run:
            records = (
                db.query(OfferRecord)
                .filter(OfferRecord.run_id == run.id, OfferRecord.valid.is_(True))
                .order_by(OfferRecord.rank)
                .limit(5)
                .all()
            )
        data = {
            "run": run_json(run, include_steps=False) if run else None,
            "policy": policy_json(trip.policy),
            "options": [offer_json(record) for record in records],
        }
        return (
            data,
            [{"type": "recovery_run", "id": run.id, "label": "Ranked recovery options"}] if run else [],
            [{"label": "Compare all options", "action": "OPEN_RECOVERY"}],
        )
    if tool_name == "get_booking_status":
        booking = None
        if run:
            booking = (
                db.query(Booking)
                .filter(Booking.run_id == run.id)
                .order_by(Booking.created_at.desc())
                .first()
            )
        return (
            {
                "run_state": run.state if run else None,
                "booking": booking_json(booking) if booking else None,
            },
            [{"type": "booking", "id": booking.id, "label": "Latest booking"}] if booking else [],
            [{"label": "View recovery", "action": "OPEN_RECOVERY"}],
        )
    if tool_name == "get_hotel_status":
        hotels = [
            {
                "id": h.id,
                "name": h.hotel_name,
                "city": h.city,
                "check_in": h.check_in.isoformat(),
                "check_out": h.check_out.isoformat(),
                "expected_arrival_utc": as_utc(h.expected_arrival).isoformat(),
                "status": h.status,
                "last_note": h.last_note,
            }
            for h in trip.hotels
        ]
        return (
            {"hotels": hotels},
            [{"type": "hotel", "id": h["id"], "label": h["name"]} for h in hotels],
            [{"label": "Open trip details", "action": "OPEN_TRIP"}],
        )
    return (
        {
            "trip": {
                "code": trip.code,
                "route": f"{trip.origin}-{trip.destination}",
                "purpose": trip.purpose,
                "status": trip.status,
                "record_locator": trip.record_locator,
            },
            "latest_recovery": run_json(run, include_steps=False) if run else None,
        },
        [{"type": "trip", "id": trip.id, "label": f"Trip {trip.code}"}],
        [{"label": "Open trip details", "action": "OPEN_TRIP"}],
    )


def _fallback_answer(tool_name: str, data: dict) -> str:
    if tool_name == "get_current_itinerary":
        flights = data.get("flights", [])
        if not flights:
            return "I could not find an active flight on this trip."
        labels = ", ".join(f"{item['flight']} {item['route']} ({item['status']})" for item in flights)
        return f"Your current itinerary is {labels}."
    if tool_name == "get_disruption_details":
        return data.get("headline") or data.get("message") or "No disruption details are available."
    if tool_name == "compare_rebooking_options":
        options = data.get("options", [])
        if not options:
            return "No ranked rebooking options are available for this trip yet."
        top = options[0]
        offer = top["offer"]
        return (
            f"The highest-ranked available option is {offer['segments'][0]['flight_number']} at "
            f"{offer['currency']} {offer['price']:,.0f}. It has {offer['stops']} stop(s)."
        )
    if tool_name == "get_booking_status":
        booking = data.get("booking")
        if not booking:
            return "No confirmed replacement booking is recorded for this trip."
        return (
            f"Your booking is {booking['status'].lower()}. The provider reference is "
            f"{booking['provider_ref']}."
        )
    if tool_name == "get_hotel_status":
        hotels = data.get("hotels", [])
        if not hotels:
            return "No hotel booking is attached to this trip."
        hotel = hotels[0]
        return f"{hotel['name']} is currently marked {hotel['status'].lower()}."
    trip = data["trip"]
    return f"Trip {trip['code']} from {trip['route']} is currently {trip['status'].lower()}."


def answer_trip_question(db: Session, trip: Trip, question: str) -> ChatReply:
    started = time.perf_counter()
    tool_name = _select_tool(question)
    data, sources, actions = _tool_data(db, trip, tool_name)
    fallback = _fallback_answer(tool_name, data)
    if settings.ai_provider != "gemini" or not settings.gemini_api_key:
        return ChatReply(
            answer=fallback,
            provider="template",
            model="deterministic-chat-v1",
            used_fallback=True,
            tool_name=tool_name,
            tool_result=data,
            sources=sources,
            suggested_actions=actions,
            latency_ms=int((time.perf_counter() - started) * 1000),
            error="Gemini is not configured.",
        )

    prompt = (
        "Answer the passenger's question in no more than 120 words using only the verified tool "
        "result. Be direct and calm. Preserve every number, time, price, status and reference. "
        "Use natural passenger-facing language; never expose internal field names such as "
        "delay_minutes, arrival_utc or slack_minutes. "
        "If the result does not contain the answer, say that clearly. Do not claim to book, cancel, "
        "approve or change anything.\n\n"
        f"Question: {question}\nTool: {tool_name}\nVerified result: {json.dumps(data, default=str)}"
    )
    try:
        response = httpx.post(
            (
                f"{settings.gemini_base_url.rstrip('/')}/v1beta/models/"
                f"{settings.gemini_model}:generateContent"
            ),
            headers={"x-goog-api-key": settings.gemini_api_key, "content-type": "application/json"},
            json={
                "systemInstruction": {
                    "parts": [{"text": "You are a read-only assistant for one authorised trip."}]
                },
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0.1,
                    "maxOutputTokens": 1000,
                    "thinkingConfig": {"thinkingLevel": "minimal"},
                },
            },
            timeout=settings.ai_timeout_seconds,
        )
        response.raise_for_status()
        candidates = response.json().get("candidates", [])
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        answer = "".join(part.get("text", "") for part in parts).strip()
        if not answer:
            raise ValueError("Gemini returned no answer")
        return ChatReply(
            answer=answer,
            provider="gemini",
            model=settings.gemini_model,
            used_fallback=False,
            tool_name=tool_name,
            tool_result=data,
            sources=sources,
            suggested_actions=actions,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        log.warning("Trip chat fell back to template: %s", exc)
        return ChatReply(
            answer=fallback,
            provider="gemini",
            model=settings.gemini_model,
            used_fallback=True,
            tool_name=tool_name,
            tool_result=data,
            sources=sources,
            suggested_actions=actions,
            latency_ms=int((time.perf_counter() - started) * 1000),
            error=str(exc),
        )
