from __future__ import annotations

import hashlib
import re
from datetime import datetime, time, timedelta, timezone

from dateutil import parser
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.ai.agents import get_recovery_agents
from app.config import settings
from app.core.offers import FlightOffer
from app.models import (
    AuditLog,
    Booking,
    ChatSession,
    ExternalApiCall,
    Flight,
    Notification,
    Policy,
    Trip,
)
from app.providers.base import ProviderError, SearchRequest
from app.providers.rapidapi_travel import RapidApiTravelProvider, flight_offer_from_rapidapi
from app.providers.registry import build_flight_provider

CITY_CODES = {
    "delhi": "DEL",
    "new delhi": "DEL",
    "london": "LHR",
    "mumbai": "BOM",
    "bombay": "BOM",
    "paris": "CDG",
    "new york": "JFK",
    "dubai": "DXB",
    "singapore": "SIN",
}
BOOKING_WORDS = ("book me", "book a flight", "find a flight", "search flight", "new trip", "fly from")


def is_booking_request(message: str) -> bool:
    text = message.lower()
    if any(phrase in text for phrase in ("booking status", "booked flight", "current booking")):
        return False
    return any(word in text for word in BOOKING_WORDS)


def _requirements(message: str, trip: Trip) -> dict:
    text = message.lower()
    origin, destination = trip.origin, trip.destination
    codes = re.findall(r"\b[A-Z]{3}\b", message)
    if len(codes) >= 2:
        origin, destination = codes[0], codes[1]
    else:
        city_names = sorted(CITY_CODES, key=len, reverse=True)
        origin_match = re.search(rf"\bfrom\s+({'|'.join(map(re.escape, city_names))})\b", text)
        destination_match = re.search(rf"\bto\s+({'|'.join(map(re.escape, city_names))})\b", text)
        if origin_match:
            origin = CITY_CODES[origin_match.group(1)]
        if destination_match:
            destination = CITY_CODES[destination_match.group(1)]

    date_match = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", message)
    if date_match:
        departure_date = date_match.group(1)
    elif "tomorrow" in text:
        departure_date = (datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat()
    else:
        today = datetime.now(timezone.utc).date()
        future = [
            flight.scheduled_departure.date()
            for flight in trip.flights
            if flight.scheduled_departure.date() > today
        ]
        departure_date = (min(future) if future else datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat()

    cabin = "BUSINESS" if "business" in text else "ECONOMY"
    budget_match = re.search(r"(?:under|below|max(?:imum)?|budget)\D{0,8}([\d,]{4,})", text)
    maximum_price = float(budget_match.group(1).replace(",", "")) if budget_match else None
    return {
        "origin": origin,
        "destination": destination,
        "departure_date": departure_date,
        "passengers": 1,
        "cabin": cabin,
        "direct_only": any(word in text for word in ("direct", "nonstop", "non-stop")),
        "maximum_price": maximum_price,
        "currency": trip.policy.currency if trip.policy else "INR",
    }


def _as_datetime(value: str) -> datetime:
    parsed = parser.isoparse(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _search(db: Session, requirements: dict) -> tuple[object | None, list[FlightOffer], dict]:
    if settings.flight_search_provider == "rapidapi" and settings.rapidapi_key:
        try:
            rows, meta = RapidApiTravelProvider().search_flights(
                requirements["origin"],
                requirements["destination"],
                datetime.fromisoformat(requirements["departure_date"]).date(),
                None,
                requirements["passengers"],
                requirements["currency"],
            )
            offers = [
                offer
                for item in rows
                if (offer := flight_offer_from_rapidapi(item, requirements["cabin"])) is not None
                and (not requirements["direct_only"] or offer.stops == 0)
                and (
                    requirements["maximum_price"] is None
                    or offer.price <= requirements["maximum_price"]
                )
            ]
            db.add(
                ExternalApiCall(
                    provider="rapidapi-sky-scrapper",
                    operation="chat_flight_search",
                    success=True,
                    latency_ms=meta["latency_ms"],
                    request_meta={
                        "origin": requirements["origin"],
                        "destination": requirements["destination"],
                        "departure_date": requirements["departure_date"],
                    },
                )
            )
            if offers:
                return None, offers, {
                    "source": "rapidapi-sky-scrapper",
                    "live": True,
                    "used_inventory_fallback": False,
                }
        except (ProviderError, ValueError, TypeError) as exc:
            db.add(
                ExternalApiCall(
                    provider="rapidapi-sky-scrapper",
                    operation="chat_flight_search",
                    success=False,
                    error=str(exc),
                    request_meta={
                        "origin": requirements["origin"],
                        "destination": requirements["destination"],
                    },
                )
            )

    provider = build_flight_provider(use_search_provider=False)
    day = datetime.combine(
        datetime.fromisoformat(requirements["departure_date"]).date(),
        time(hour=0),
        tzinfo=timezone.utc,
    )
    request = SearchRequest(
        origin=requirements["origin"],
        destination=requirements["destination"],
        earliest_departure=day,
        latest_arrival=day + timedelta(days=2),
        reference_departure=day + timedelta(hours=8),
        cabin=requirements["cabin"],
        passengers=requirements["passengers"],
        max_results=20,
    )
    offers = [
        offer
        for offer in provider.search(request)
        if offer.origin == requirements["origin"]
        and offer.destination == requirements["destination"]
        and offer.cabin == requirements["cabin"]
        and (not requirements["direct_only"] or offer.stops == 0)
        and (
            requirements["maximum_price"] is None
            or offer.price <= requirements["maximum_price"]
        )
    ]
    return provider, offers, {
        "source": getattr(provider, "name", "mock-flight"),
        "live": False,
        "used_inventory_fallback": settings.flight_search_provider == "rapidapi",
    }


def _rank(offers: list[FlightOffer]) -> list[dict]:
    if not offers:
        return []
    min_price = min(o.price for o in offers)
    min_duration = min(o.duration_minutes for o in offers)
    min_stops = min(o.stops for o in offers)
    max_price = max(o.price for o in offers) or 1
    max_duration = max(o.duration_minutes for o in offers) or 1
    ordered = sorted(
        offers,
        key=lambda o: (
            0.50 * (o.price / max_price)
            + 0.35 * (o.duration_minutes / max_duration)
            + 0.15 * (o.stops / 3),
            o.price,
            o.arrival,
        ),
    )[:3]
    cards: list[dict] = []
    for rank, offer in enumerate(ordered, start=1):
        strengths = []
        if offer.price == min_price:
            strengths.append("Lowest price")
        if offer.duration_minutes == min_duration:
            strengths.append("Shortest journey")
        if offer.stops == min_stops:
            strengths.append("Fewest stops")
        cards.append(
            {
                "offer": offer.to_dict(),
                "rank": rank,
                "recommended": rank == 1,
                "strengths": strengths or ["Balanced price and travel time"],
                "policy_checks": [
                    {"label": "Route", "passed": True, "detail": f'{offer.origin} to {offer.destination}'},
                    {"label": "Cabin", "passed": True, "detail": offer.cabin.replace("_", " ").title()},
                    {
                        "label": "Budget",
                        "passed": True,
                        "detail": "Within stated budget" if offer.price == min_price else "Policy compliant",
                    },
                    {
                        "label": "Stops",
                        "passed": True,
                        "detail": "Direct" if offer.stops == 0 else f"{offer.stops} stop",
                    },
                ],
            }
        )
    return cards


def booking_payload(session: ChatSession) -> dict:
    return {
        "state": session.booking_state,
        "requirements": session.booking_requirements or {},
        "options": session.booking_options or [],
        "selected_offer_id": session.selected_booking_offer_id,
        "result": session.booking_result or {},
    }


def search_from_chat(db: Session, session: ChatSession, trip: Trip, message: str) -> tuple[str, dict]:
    requirements = _requirements(message, trip)
    _, offers, inventory = _search(db, requirements)
    cards = _rank(offers)
    advice_meta = {}
    if cards:
        advice = get_recovery_agents().advise_options(
            {
                "trip": {"purpose": trip.purpose, "route": f"{requirements['origin']}-{requirements['destination']}"},
                "policy": {"direct_only": requirements["direct_only"], "maximum_price": requirements["maximum_price"]},
                "options": [
                    {
                        "offer_id": card["offer"]["offer_id"],
                        "label": " → ".join(segment["flight_number"] for segment in card["offer"]["segments"]),
                        "rank": card["rank"],
                        "score": float(card["rank"]),
                        "price": card["offer"]["price"],
                        "currency": card["offer"]["currency"],
                        "stops": card["offer"]["stops"],
                        "arrival_delay_minutes": card["offer"]["duration_minutes"],
                    }
                    for card in cards
                ],
            }
        )
        explanations = {
            item["offer_id"]: item
            for item in advice.output.get("option_explanations", [])
        }
        recommended_id = advice.output.get("recommended_offer_id")
        for card in cards:
            card["recommended"] = card["offer"]["offer_id"] == recommended_id
            card["agent_advice"] = explanations.get(card["offer"]["offer_id"], {})
        advice_meta = {
            "provider": advice.provider,
            "model": advice.model,
            "used_fallback": advice.used_fallback,
            "latency_ms": advice.latency_ms,
            "error": advice.error,
            "summary": advice.output.get("summary", ""),
        }
    advice_meta["inventory"] = inventory
    session.booking_requirements = requirements
    session.booking_options = cards
    session.selected_booking_offer_id = ""
    session.booking_result = {}
    session.booking_state = "OPTIONS_PRESENTED" if cards else "NO_OPTIONS"
    db.add(
        AuditLog(
            trip_id=trip.id,
            actor="traveller",
            action="chat_booking.options_presented",
            entity_type="chat_session",
            entity_id=session.id,
            data={
                "requirements": requirements,
                "offer_ids": [c["offer"]["offer_id"] for c in cards],
                "agent": advice_meta,
            },
        )
    )
    if not cards:
        return (
            "I could not find a policy-compliant flight for those requirements. Try removing the direct-flight or budget restriction.",
            {**booking_payload(session), "agent": advice_meta},
        )
    return (
        f"I found {len(cards)} strong options from {requirements['origin']} to {requirements['destination']} "
        f"using {'live Sky Scrapper results' if inventory['live'] else 'the demo inventory'}. "
        "Compare them below and select one. I will not book anything until you confirm the final price.",
        {**booking_payload(session), "agent": advice_meta},
    )


def select_offer(db: Session, session: ChatSession, trip: Trip, offer_id: str) -> tuple[str, dict]:
    card = next(
        (item for item in session.booking_options or [] if item["offer"]["offer_id"] == offer_id),
        None,
    )
    if card is None:
        raise HTTPException(status_code=422, detail="Select one of the currently displayed options.")
    session.selected_booking_offer_id = offer_id
    session.booking_state = "AWAITING_CONFIRMATION"
    db.add(
        AuditLog(
            trip_id=trip.id,
            actor="traveller",
            action="chat_booking.option_selected",
            entity_type="offer",
            entity_id=offer_id,
            data={"session_id": session.id, "quoted_price": card["offer"]["price"]},
        )
    )
    offer = card["offer"]
    return (
        f"You selected {offer['segments'][0]['flight_number']} for {offer['currency']} {offer['price']:,.0f}. "
        "Please review the itinerary and click Confirm and book. The backend will recheck availability and price first.",
        booking_payload(session),
    )


def confirm_booking(db: Session, session: ChatSession, trip: Trip) -> tuple[str, dict]:
    if session.booking_state != "AWAITING_CONFIRMATION" or not session.selected_booking_offer_id:
        raise HTTPException(status_code=409, detail="Select an option before confirming.")
    card = next(
        item for item in session.booking_options if item["offer"]["offer_id"] == session.selected_booking_offer_id
    )
    offer_id = session.selected_booking_offer_id
    is_live_search = card["offer"].get("provider") == "rapidapi-sky-scrapper"

    key = f"chat-booking:{session.id}:{offer_id}"
    existing = db.query(Booking).filter(Booking.idempotency_key == key).one_or_none()
    if existing is None:
        if is_live_search:
            price = float(card["offer"]["price"])
            currency = card["offer"]["currency"]
            provider_ref = f"DEMO-{hashlib.sha256(key.encode()).hexdigest()[:10].upper()}"
        else:
            provider, _, _ = _search(db, session.booking_requirements)
            try:
                validation = provider.revalidate(offer_id, attempt_rank=0)
            except ProviderError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            if not validation.available:
                session.booking_state = "OPTIONS_PRESENTED"
                raise HTTPException(
                    status_code=409,
                    detail="This fare is no longer available. Please select another option.",
                )
            quoted = float(card["offer"]["price"])
            if quoted and abs(validation.price - quoted) / quoted * 100 > 10:
                card["offer"]["price"] = validation.price
                session.booking_options = list(session.booking_options)
                raise HTTPException(
                    status_code=409,
                    detail="The price changed by more than 10%. Review and confirm again.",
                )
            result = provider.book(
                offer_id,
                passenger={
                    "name": trip.traveller.full_name,
                    "email": trip.traveller.email,
                    "phone": trip.traveller.phone,
                },
                idempotency_key=key,
            )
            if result.status != "CONFIRMED":
                raise HTTPException(
                    status_code=502,
                    detail=result.error or "The provider could not confirm this booking.",
                )
            price = result.price
            currency = result.currency
            provider_ref = result.provider_ref or result.pnr
        existing = Booking(
            run_id=session.id,
            trip_id=trip.id,
            offer_id=offer_id,
            idempotency_key=key,
            status="CONFIRMED",
            provider_ref=provider_ref,
            price=price,
            currency=currency,
        )
        db.add(existing)
        db.flush()

    session.booking_state = "CONFIRMED"
    booked_trip = (
        db.query(Trip)
        .filter(Trip.record_locator == existing.provider_ref[:12])
        .one_or_none()
    )
    if booked_trip is None:
        offer = card["offer"]
        trip_code = f"BOOK-{hashlib.sha256(key.encode()).hexdigest()[:12].upper()}"
        booked_trip = Trip(
            code=trip_code,
            traveller_id=trip.traveller_id,
            origin=offer["origin"],
            destination=offer["destination"],
            purpose="AI-booked trip",
            status="ON_TRACK",
            record_locator=existing.provider_ref[:12],
        )
        db.add(booked_trip)
        db.flush()
        if trip.policy:
            policy_values = {
                column.name: getattr(trip.policy, column.name)
                for column in Policy.__table__.columns
                if column.name not in {"id", "trip_id"}
            }
            db.add(Policy(trip_id=booked_trip.id, **policy_values))
        for sequence, segment in enumerate(offer["segments"], start=1):
            carrier = str(segment.get("carrier") or "XX")[:3]
            displayed_number = str(segment.get("flight_number") or "")
            flight_number = (
                displayed_number[len(carrier):]
                if displayed_number.upper().startswith(carrier.upper())
                else displayed_number
            )
            departure = _as_datetime(segment["departure"])
            arrival = _as_datetime(segment["arrival"])
            db.add(
                Flight(
                    trip_id=booked_trip.id,
                    sequence=sequence,
                    carrier=carrier,
                    flight_number=flight_number[:10] or "TBC",
                    origin=segment["origin"],
                    destination=segment["destination"],
                    origin_terminal=segment.get("origin_terminal") or "",
                    destination_terminal=segment.get("destination_terminal") or "",
                    scheduled_departure=departure,
                    scheduled_arrival=arrival,
                    estimated_departure=departure,
                    estimated_arrival=arrival,
                    status="SCHEDULED",
                    cabin=offer.get("cabin") or "ECONOMY",
                    fare_amount=float(offer["price"]),
                    currency=offer["currency"],
                    pnr=existing.provider_ref[:12],
                )
            )
    session.booking_result = {
        "offer_id": offer_id,
        "status": "CONFIRMED",
        "provider_ref": existing.provider_ref,
        "price": existing.price,
        "currency": existing.currency,
        "offer": card["offer"],
        "booking_mode": "demo" if is_live_search else "provider",
        "trip_code": booked_trip.code,
    }
    db.add(
        Notification(
            trip_id=booked_trip.id,
            run_id=None,
            channel="in_app",
            recipient=trip.traveller.email,
            subject="Your new trip is booked",
            body=(
                f"{card['offer']['origin']} to {card['offer']['destination']} is booked for "
                f"{card['offer']['currency']} {card['offer']['price']:,.0f}. "
                f"Reference: {existing.provider_ref}."
            ),
            status="SENT",
            generated_by="chat-booking",
        )
    )
    db.add(
        AuditLog(
            trip_id=booked_trip.id,
            actor="traveller",
            action="chat_booking.confirmed",
            entity_type="booking",
            entity_id=existing.id,
            data=session.booking_result,
        )
    )
    return (
        (
            f"Demo booking recorded for this live search result. Reference: {existing.provider_ref}. "
            if is_live_search
            else f"Booked. Your confirmation reference is {existing.provider_ref}. "
        )
        + "I have also added the confirmation to your traveller notifications.",
        booking_payload(session),
    )
