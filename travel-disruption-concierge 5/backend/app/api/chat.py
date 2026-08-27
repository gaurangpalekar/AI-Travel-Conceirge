from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.ai.chat_agent import answer_trip_question
from app.config import settings
from app.core.chat_booking import (
    booking_payload,
    confirm_booking,
    is_booking_request,
    search_from_chat,
    select_offer,
)
from app.db import get_db
from app.models import ChatMessage, ChatSession, Trip
from app.schemas import ChatMessageRequest, ChatOfferSelectionRequest, ChatSessionRequest

router = APIRouter(prefix="/api/chat", tags=["chat"])


def _message_json(message: ChatMessage) -> dict:
    return {
        "id": message.id,
        "role": message.role,
        "content": message.content,
        "provider": message.provider,
        "model": message.model,
        "used_fallback": message.used_fallback,
        "tool_name": message.tool_name,
        "tool_result": message.tool_result or {},
        "sources": message.sources or [],
        "suggested_actions": message.suggested_actions or [],
        "latency_ms": message.latency_ms,
        "created_at": message.created_at.isoformat(),
    }


def _session(db: Session, session_id: str) -> ChatSession:
    session = db.get(ChatSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Chat session not found")
    return session


def _session_json(session: ChatSession, trip: Trip) -> dict:
    return {
        "id": session.id,
        "trip_id": session.trip_id,
        "trip_code": trip.code,
        "booking": booking_payload(session),
        "messages": [_message_json(message) for message in session.messages],
    }


def _action_reply(
    db: Session, session: ChatSession, content: str, tool_name: str, tool_result: dict
) -> ChatMessage:
    message = ChatMessage(
        session_id=session.id,
        role="assistant",
        content=content,
        provider=settings.ai_provider,
        model=settings.gemini_model if settings.ai_provider == "gemini" else "deterministic-booking-v1",
        used_fallback=settings.ai_provider != "gemini",
        tool_name=tool_name,
        tool_result={"booking": tool_result},
        sources=[{"type": "provider", "id": "flight-search", "label": _inventory_label(tool_result)}],
    )
    session.updated_at = datetime.now(tz=timezone.utc)
    db.add(message)
    db.commit()
    return message


def _inventory_label(booking: dict) -> str:
    inventory = (booking.get("agent") or {}).get("inventory") or {}
    if inventory.get("live"):
        return "Live flights · Sky Scrapper via RapidAPI"
    if inventory.get("used_inventory_fallback"):
        return "Demo flights · live provider fallback"
    return "Demo flight inventory"


@router.post("/sessions")
def create_session(payload: ChatSessionRequest, db: Session = Depends(get_db)) -> dict:
    trip = db.query(Trip).filter(Trip.code == payload.trip_code).one_or_none()
    if trip is None:
        raise HTTPException(status_code=404, detail=f"Trip {payload.trip_code} not found")
    session = ChatSession(trip_id=trip.id)
    db.add(session)
    db.commit()
    return _session_json(session, trip)


@router.get("/sessions/{session_id}")
def session_detail(session_id: str, db: Session = Depends(get_db)) -> dict:
    session = _session(db, session_id)
    trip = db.get(Trip, session.trip_id)
    return _session_json(session, trip)


@router.post("/sessions/{session_id}/messages")
def send_message(
    session_id: str, payload: ChatMessageRequest, db: Session = Depends(get_db)
) -> dict:
    session = _session(db, session_id)
    trip = db.get(Trip, session.trip_id)
    question = payload.message.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Message cannot be empty")

    user_message = ChatMessage(session_id=session.id, role="user", content=question)
    db.add(user_message)
    db.flush()

    if is_booking_request(question):
        answer, booking = search_from_chat(db, session, trip, question)
        assistant_message = ChatMessage(
            session_id=session.id,
            role="assistant",
            content=answer,
            provider=booking.get("agent", {}).get("provider", settings.ai_provider),
            model=booking.get("agent", {}).get("model", "deterministic-booking-v1"),
            used_fallback=booking.get("agent", {}).get("used_fallback", True),
            tool_name="search_new_trip",
            tool_result={"booking": booking},
            sources=[
                {
                    "type": "provider",
                    "id": "flight-search",
                    "label": _inventory_label(booking),
                }
            ],
            latency_ms=booking.get("agent", {}).get("latency_ms", 0),
            error=booking.get("agent", {}).get("error", ""),
        )
    else:
        reply = answer_trip_question(db, trip, question)
        assistant_message = ChatMessage(
            session_id=session.id,
            role="assistant",
            content=reply.answer,
            provider=reply.provider,
            model=reply.model,
            used_fallback=reply.used_fallback,
            tool_name=reply.tool_name,
            tool_result=reply.tool_result,
            sources=reply.sources,
            suggested_actions=reply.suggested_actions,
            latency_ms=reply.latency_ms,
            error=reply.error,
        )
    session.updated_at = datetime.now(tz=timezone.utc)
    db.add(assistant_message)
    db.commit()
    return {
        "session_id": session.id,
        "user_message": _message_json(user_message),
        "assistant_message": _message_json(assistant_message),
    }


@router.post("/sessions/{session_id}/booking/select")
def choose_booking_offer(
    session_id: str,
    payload: ChatOfferSelectionRequest,
    db: Session = Depends(get_db),
) -> dict:
    session = _session(db, session_id)
    trip = db.get(Trip, session.trip_id)
    answer, booking = select_offer(db, session, trip, payload.offer_id)
    message = _action_reply(db, session, answer, "select_new_trip_option", booking)
    return {"session_id": session.id, "assistant_message": _message_json(message)}


@router.post("/sessions/{session_id}/booking/start")
def start_booking_conversation(session_id: str, db: Session = Depends(get_db)) -> dict:
    session = _session(db, session_id)
    if session.booking_state == "IDLE":
        session.booking_state = "COLLECTING_DETAILS"
    message = _action_reply(
        db,
        session,
        (
            "Tell me what you would like to book. Include where you are travelling from and to, "
            "your date, and any preferences such as direct flights, cabin or budget."
        ),
        "start_new_trip_booking",
        booking_payload(session),
    )
    return {"session_id": session.id, "assistant_message": _message_json(message)}


@router.post("/sessions/{session_id}/booking/confirm")
def confirm_booking_offer(session_id: str, db: Session = Depends(get_db)) -> dict:
    session = _session(db, session_id)
    trip = db.get(Trip, session.trip_id)
    answer, booking = confirm_booking(db, session, trip)
    message = _action_reply(db, session, answer, "confirm_new_trip_booking", booking)
    return {"session_id": session.id, "assistant_message": _message_json(message)}
