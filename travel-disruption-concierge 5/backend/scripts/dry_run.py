"""Run the recovery decision engine with no infrastructure at all.

`docker compose up` needs Postgres, Redis and a package index. This script needs
none of them: it drives the *real* timing, policy, scoring, provider and writer
modules over the demo itinerary and prints the timeline the console would show.

    python scripts/dry_run.py
    python scripts/dry_run.py --scenario booking-failure

It is a verification tool, not a second implementation. Every decision below is
made by the same code the API calls; only persistence and transport are absent.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# ---------------------------------------------------------------------------
# app.config is built on pydantic-settings. When it isn't installed (a bare
# machine, this harness's whole purpose) stand in a minimal equivalent that
# reads the same environment variables and honours the same defaults.
# ---------------------------------------------------------------------------
try:  # pragma: no cover - exercised only on machines without the dependency
    import pydantic_settings  # noqa: F401
except ImportError:  # pragma: no cover
    import os
    import types

    def _coerce(value: str, default):
        if isinstance(default, bool):
            return value.lower() in {"1", "true", "yes", "on"}
        if isinstance(default, int):
            return int(value)
        if isinstance(default, float):
            return float(value)
        return value

    class _BaseSettings:
        def __init__(self, **overrides):
            for name, default in type(self).__dict__.items():
                if name.startswith("_") or callable(default) or name == "model_config":
                    continue
                env = os.environ.get(name.upper())
                setattr(self, name, _coerce(env, default) if env is not None else default)
            for key, value in overrides.items():
                setattr(self, key, value)

    shim = types.ModuleType("pydantic_settings")
    shim.BaseSettings = _BaseSettings
    shim.SettingsConfigDict = lambda **kwargs: kwargs
    sys.modules["pydantic_settings"] = shim

from app.ai.writer import TemplateWriter  # noqa: E402
from app.core.offers import FlightOffer  # noqa: E402
from app.core.policy import PolicyRules, TripContext, evaluate_offer, requires_approval  # noqa: E402
from app.core.scoring import rank_offers  # noqa: E402
from app.core.timing import assess_connection  # noqa: E402
from app.providers.base import ProviderError, SearchRequest, TransientProviderError  # noqa: E402
from app.providers.mock_flight import FailureScript, MockFlightProvider, reset_ledger  # noqa: E402
from app.providers import mock_hotel, notifications  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
BST = timezone(timedelta(hours=1))

RESET, BOLD, DIM = "\033[0m", "\033[1m", "\033[2m"
RED, AMBER, GREEN, BLUE = "\033[31m", "\033[33m", "\033[32m", "\033[34m"

STEP = 0


def rule(title: str) -> None:
    print(f"\n{BOLD}{title}{RESET}\n{DIM}{'─' * 78}{RESET}")


def step(status: str, title: str, detail: str = "") -> None:
    global STEP
    STEP += 1
    colour = {"OK": GREEN, "WARN": AMBER, "FAILED": RED, "SKIP": DIM}.get(status, BLUE)
    print(f"  {DIM}{STEP:02d}{RESET}  {colour}{status:<6}{RESET} {title}")
    if detail:
        for line in detail.splitlines():
            print(f"           {DIM}{line}{RESET}")


# ---------------------------------------------------------------------------
# The seeded demo itinerary, expressed without the ORM.
# ---------------------------------------------------------------------------
@dataclass
class Leg:
    label: str
    origin: str
    destination: str
    origin_terminal: str
    destination_terminal: str
    scheduled_departure: datetime
    scheduled_arrival: datetime
    estimated_departure: datetime
    estimated_arrival: datetime


def build_itinerary(base: datetime) -> tuple[Leg, Leg]:
    leg1 = Leg(
        "AI2984", "BOM", "DEL", "T2", "T2",
        base.replace(hour=11, minute=30, tzinfo=IST),
        base.replace(hour=14, minute=0, tzinfo=IST),
        base.replace(hour=11, minute=30, tzinfo=IST),
        base.replace(hour=14, minute=0, tzinfo=IST),
    )
    leg2 = Leg(
        "AI111", "DEL", "LHR", "T3", "T2",
        base.replace(hour=15, minute=30, tzinfo=IST),
        base.replace(hour=20, minute=15, tzinfo=BST),
        base.replace(hour=15, minute=30, tzinfo=IST),
        base.replace(hour=20, minute=15, tzinfo=BST),
    )
    return leg1, leg2


SCENARIOS = {
    "missed-connection": FailureScript(fail_revalidation_ranks=(1,)),
    "booking-failure": FailureScript(fail_booking_ranks=(1, 2)),
    "hotel-failure": FailureScript(fail_revalidation_ranks=(1,)),
    "no-alternatives": FailureScript(force_no_alternatives=True),
    "clean": FailureScript(),
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=sorted(SCENARIOS), default="missed-connection")
    parser.add_argument("--delay", type=int, default=70, help="minutes leg 1 runs late")
    parser.add_argument("--auto-cap", type=int, default=75000,
                        help="auto-rebooking ceiling in INR; lower it to see the approval gate")
    args = parser.parse_args()

    reset_ledger()
    mock_hotel.reset_ledger()
    notifications.reset_outbox()

    base = datetime.now(IST).replace(microsecond=0, second=0) + timedelta(days=1)
    leg1, leg2 = build_itinerary(base)
    rules = PolicyRules(
        max_price=85000,
        auto_rebook_max_price=args.auto_cap,
        preferred_airlines=("AI", "BA", "VS"),
        max_stops=1,
        minimum_connection_minutes=60,
        safety_buffer_minutes=10,
        max_arrival_delay_minutes=600,
    )

    print(f"\n{BOLD}Autonomous Travel-Disruption Concierge — offline engine dry run{RESET}")
    print(f"{DIM}scenario: {args.scenario}   no database, no network, no containers{RESET}")

    # -- baseline ------------------------------------------------------------
    rule("1 · The itinerary as sold")
    baseline = assess_connection(
        arrival=leg1.scheduled_arrival, departure=leg2.scheduled_departure,
        arrival_airport="DEL", departure_airport="DEL",
        arrival_terminal=leg1.destination_terminal, departure_terminal=leg2.origin_terminal,
        minimum_connection_minutes=rules.minimum_connection_minutes,
        safety_buffer_minutes=rules.safety_buffer_minutes,
    )
    print(f"  {leg1.label}  {leg1.origin} {leg1.origin_terminal} "
          f"{leg1.scheduled_departure:%H:%M} → {leg1.destination} {leg1.destination_terminal} "
          f"{leg1.scheduled_arrival:%H:%M} IST")
    print(f"  {leg2.label}   {leg2.origin} {leg2.origin_terminal} "
          f"{leg2.scheduled_departure:%H:%M} IST → {leg2.destination} "
          f"{leg2.scheduled_arrival:%H:%M} BST")
    print(f"\n  available {baseline.available_minutes} − (MCT {baseline.minimum_connection_minutes} "
          f"+ transfer {baseline.terminal_transfer_minutes} + buffer {baseline.safety_buffer_minutes}"
          f" = {baseline.required_minutes})  →  slack {baseline.slack_minutes:+d} min "
          f"{AMBER if baseline.risk == 'TIGHT' else GREEN}{baseline.risk}{RESET}")

    # -- disruption ----------------------------------------------------------
    rule(f"2 · Flight-status event: {leg1.label} is {args.delay} minutes late")
    leg1.estimated_arrival = leg1.scheduled_arrival + timedelta(minutes=args.delay)
    leg1.estimated_departure = leg1.scheduled_departure + timedelta(minutes=args.delay)
    assessment = assess_connection(
        arrival=leg1.estimated_arrival, departure=leg2.estimated_departure,
        arrival_airport="DEL", departure_airport="DEL",
        arrival_terminal=leg1.destination_terminal, departure_terminal=leg2.origin_terminal,
        minimum_connection_minutes=rules.minimum_connection_minutes,
        safety_buffer_minutes=rules.safety_buffer_minutes,
    )
    print(f"  now arriving {leg1.estimated_arrival:%H:%M} IST instead of "
          f"{leg1.scheduled_arrival:%H:%M} IST")
    print(f"  delay {args.delay} min is {DIM}below{RESET} the 120-minute delay threshold — "
          f"the connection check is what catches this")
    print(f"\n  available {assessment.available_minutes} − required {assessment.required_minutes}"
          f"  →  slack {assessment.slack_minutes:+d} min "
          f"{RED if not assessment.feasible else GREEN}{assessment.risk}{RESET}")

    if assessment.feasible:
        print(f"\n{GREEN}Connection still holds. No recovery needed.{RESET}")
        return 0

    writer = TemplateWriter()
    print(f"\n  {DIM}explanation:{RESET} " + writer.explain_disruption({
        "type": "MISSED_CONNECTION",
        "flight_label": leg1.label,
        "next_flight_label": leg2.label,
        "delay_minutes": args.delay,
        "threshold_minutes": 120,
        "arrival_local": f"{leg1.estimated_arrival:%H:%M} IST",
        "connection": assessment.to_dict(),
    }))

    # -- the saga ------------------------------------------------------------
    rule("3 · Recovery")
    script = SCENARIOS[args.scenario]
    flights = MockFlightProvider(script)

    ground = (rules.minimum_connection_minutes + assessment.terminal_transfer_minutes
              + rules.safety_buffer_minutes)
    earliest = leg1.estimated_arrival + timedelta(minutes=ground)
    ctx = TripContext(
        origin=leg2.origin, destination=leg2.destination,
        original_arrival=leg2.scheduled_arrival, earliest_departure=earliest,
    )

    step("OK", "Identify affected bookings",
         f"1 flight ({leg2.label}) and 1 hotel booking (HTL-LON-9021)")

    offers = flights.search(SearchRequest(
        origin=ctx.origin, destination=ctx.destination,
        earliest_departure=earliest,
        latest_arrival=ctx.original_arrival + timedelta(minutes=rules.max_arrival_delay_minutes),
        reference_departure=leg2.scheduled_departure,
        reference_arrival=leg2.scheduled_arrival,
        max_results=25,
    ))
    step("OK" if offers else "WARN", f"Search alternatives {ctx.origin} → {ctx.destination}",
         f"{len(offers)} itineraries returned; earliest usable departure {earliest:%H:%M} IST")

    if not offers:
        step("FAILED", "No alternatives", "escalating to a human")
        subject, body = writer.compose_notification({
            "traveller_name": "Ananya Rao", "trip_code": "TRIP-BOM-LHR-001",
            "outcome": "FAILED_NO_OPTIONS", "disruption_summary": "Connection missed at Delhi.",
            "total_count": 0,
        })
        print(f"\n{RED}FAILED_NO_OPTIONS{RESET}  — traveller told: {subject}")
        return 0

    valid: list[FlightOffer] = []
    tally: dict[str, int] = {}
    rejected_lines = []
    for offer in offers:
        verdict = evaluate_offer(offer, rules, ctx)
        if verdict.valid:
            valid.append(offer)
        else:
            for r in verdict.rejections:
                tally[r.code] = tally.get(r.code, 0) + 1
            rejected_lines.append(
                f"{offer.offer_id:<14} {', '.join(r.code for r in verdict.rejections)}")
    step("OK" if valid else "WARN", "Apply traveller policy",
         f"{len(valid)} of {len(offers)} passed\n" + "\n".join(rejected_lines))

    scored = rank_offers(valid, rules, ctx)
    ranking = "\n".join(
        f"#{s.rank}  {s.offer.offer_id:<14} INR {s.offer.price:>7,.0f}  "
        f"{s.offer.stops} stop  arrives {s.offer.arrival:%H:%M}Z  score {s.score:.3f}"
        for s in scored[:5])
    step("OK", "Rank by cost, arrival, stops, airline, risk", ranking)

    # revalidate → approve → book, falling through candidates
    booked = None
    attempts = 0
    for candidate in scored[:5]:
        offer = candidate.offer
        try:
            result = flights.revalidate(offer.offer_id, attempt_rank=candidate.rank)
        except ProviderError as exc:
            step("FAILED", f"Revalidate rank {candidate.rank}: {offer.offer_id}", str(exc))
            continue
        if not result.available:
            step("FAILED", f"Revalidate rank {candidate.rank}: {offer.offer_id}",
                 result.reason or "no longer available")
            continue
        step("OK", f"Revalidate rank {candidate.rank}: {offer.offer_id}",
             f"confirmed at INR {result.price:,.0f} ({result.price_changed_pct:+.2f}%), "
             f"{result.seats_available} seat(s) left")
        offer.price = result.price
        offer.seats_available = result.seats_available

        if requires_approval(offer, rules):
            step("WARN", "Hold for approval",
                 f"INR {offer.price:,.0f} exceeds the INR {rules.auto_rebook_max_price:,.0f} "
                 f"automation ceiling — stopping rather than spending")
            print(f"\n{AMBER}AWAITING_APPROVAL{RESET}  — a human must release this run.")
            return 0

        for attempt in range(1, 3):
            attempts += 1
            key = f"booking|dry-run|{offer.offer_id}"
            try:
                booking = flights.book(
                    offer.offer_id,
                    passenger={"full_name": "Ananya Rao", "email": "ananya.rao@example.com",
                               "phone_number": "+91-98200-11223"},
                    idempotency_key=key, attempt_rank=candidate.rank,
                )
            except TransientProviderError as exc:
                step("WARN", f"Book {offer.offer_id} (attempt {attempt})",
                     f"transient: {exc} — retrying with the same idempotency key")
                continue
            except ProviderError as exc:
                step("FAILED", f"Book {offer.offer_id} (attempt {attempt})",
                     f"rejected: {exc} — abandoning this candidate")
                break
            step("OK", f"Book {offer.offer_id} (attempt {attempt})",
                 f"confirmed {booking.provider_ref}, PNR {booking.pnr}\nidempotency key {key}")
            booked = (offer, booking, candidate)
            break
        if booked:
            break

    if not booked:
        step("FAILED", "Every candidate exhausted", "escalating to a human")
        print(f"\n{RED}FAILED_NO_OPTIONS{RESET}  after {attempts} booking attempt(s).")
        return 0

    offer, booking, candidate = booked
    step("OK", "Rewrite the itinerary",
         f"{leg2.label} replaced by {' + '.join(s.flight_number for s in offer.segments)}")

    # hotel
    arrival_utc = offer.arrival.astimezone(timezone.utc)
    new_arrival = arrival_utc + timedelta(minutes=90)
    mock_hotel.register_booking(mock_hotel.HotelBookingView(
        provider_ref="HTL-LON-9021", hotel_name="The Waterhouse, Southwark", city="London",
        check_in=leg2.scheduled_arrival.date(), check_out=leg2.scheduled_arrival.date() + timedelta(days=3),
        expected_arrival=leg2.scheduled_arrival.astimezone(timezone.utc), status="CONFIRMED",
    ))
    hotels = mock_hotel.MockHotelProvider(fail_updates=args.scenario == "hotel-failure")
    hotel_ok = True
    try:
        update = hotels.update_arrival(
            "HTL-LON-9021", new_check_in=new_arrival.date(), new_expected_arrival=new_arrival,
            note="Hold the room for late arrival.", idempotency_key="hotel|dry-run",
        )
        if update.status == "UPDATED":
            step("OK", "Update The Waterhouse, Southwark",
                 f"late arrival confirmed for {new_arrival:%d %b %H:%M} UTC")
        else:
            hotel_ok = False
            step("FAILED", "Update The Waterhouse, Southwark", update.error or "refused")
    except ProviderError as exc:
        hotel_ok = False
        step("FAILED", "Update The Waterhouse, Southwark", str(exc))

    # notify
    notifier = notifications.MockNotificationProvider()
    subject, body = writer.compose_notification({
        "traveller_name": "Ananya Rao", "trip_code": "TRIP-BOM-LHR-001",
        "outcome": "COMPLETED" if hotel_ok else "PARTIAL_SUCCESS",
        "disruption_summary": f"{leg1.label} is running {args.delay} minutes late into Delhi.",
        "offer_label": " + ".join(s.flight_number for s in offer.segments),
        "departure_local": f"{offer.departure:%d %b %H:%M} UTC",
        "arrival_local": f"{offer.arrival:%d %b %H:%M} UTC",
        "arrival_delay_minutes": int(
            (offer.arrival - leg2.scheduled_arrival).total_seconds() // 60),
        "booking_ref": booking.provider_ref,
        "hotel_name": "The Waterhouse, Southwark",
        "hotel_error": "" if hotel_ok else "The hotel could not be updated automatically.",
        "hotel_line": "Your stay has been updated for the later arrival." if hotel_ok else "",
    })
    sent = notifier.send(channel="email", recipient="ananya.rao@example.com",
                         subject=subject, body=body, idempotency_key="notify|dry-run")
    step("OK" if sent.status == "SENT" else "FAILED", "Notify the traveller",
         f"{sent.status} → {sent.recipient}")

    # -- outcome -------------------------------------------------------------
    rule("4 · Outcome")
    if hotel_ok:
        print(f"  {GREEN}{BOLD}COMPLETED{RESET}   flight rebooked, hotel moved, traveller notified")
    else:
        print(f"  {AMBER}{BOLD}PARTIAL_SUCCESS{RESET}   flight confirmed; hotel needs a phone call")
    print(f"  searched {len(offers)}   within policy {len(valid)}   "
          f"booking attempts {attempts}   selected {offer.offer_id} at INR {offer.price:,.0f}")
    print(f"\n  {DIM}rejection reasons:{RESET} " +
          ", ".join(f"{k}×{v}" for k, v in sorted(tally.items())))

    rule("5 · The message the traveller receives")
    print(f"  {BOLD}{subject}{RESET}\n")
    for line in body.splitlines():
        print(f"  {line}")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
