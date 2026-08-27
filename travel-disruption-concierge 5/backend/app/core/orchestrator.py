"""Recovery orchestrator.

A linear saga with explicit state transitions, per-step audit rows and live
events. Control flow, timing, scoring, booking decisions and state changes are
all deterministic; the only AI touch points are the two prose fields
(`explanation`) and the notification wording.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.agents import AgentResult, get_recovery_agents
from app.ai.writer import get_writer
from app.bus import bus
from app.config import settings
from app.core import idempotency
from app.core.offers import FlightOffer, offer_from_dict
from app.core.policy import PolicyRules, TripContext, evaluate_offer, requires_approval
from app.core.scoring import ScoredOffer, rank_offers
from app.core.state import assert_transition
from app.core.timing import as_utc, minutes_between, terminal_transfer_minutes
from app.db import SessionLocal
from app.models import (
    AuditLog,
    AgentRun,
    Booking,
    DemoConfig,
    DisruptionEvent,
    DisruptionType,
    Flight,
    FlightStatus,
    HotelBooking,
    Notification,
    OfferRecord,
    RecoveryRun,
    RecoveryStep,
    RunState,
    StepStatus,
    Trip,
    TripStatus,
)
from app.providers.base import (
    HotelBookingView,
    ProviderError,
    SearchRequest,
    TransientProviderError,
)
from app.providers.mock_flight import FailureScript
from app.providers.mock_hotel import register_booking
from app.providers.registry import (
    build_flight_provider,
    build_hotel_provider,
    build_notification_provider,
)
from app.serializers import offer_json, run_json, step_json, trip_json

log = logging.getLogger(__name__)

HOTEL_TRANSFER_MINUTES = 90  # arrival gate -> hotel front desk
CANCELLATION_GROUND_MINUTES = 90  # re-check-in after a cancellation


# --------------------------------------------------------------------------- helpers
def _now() -> datetime:
    return datetime.now(tz=timezone.utc)


def _demo_config(db: Session) -> DemoConfig:
    config = db.get(DemoConfig, 1)
    if config is None:
        config = DemoConfig(id=1)
        db.add(config)
        db.flush()
    return config


def _failure_script(config: DemoConfig) -> FailureScript:
    return FailureScript(
        fail_revalidation_ranks=tuple(config.fail_revalidation_ranks or ()),
        fail_booking_ranks=tuple(config.fail_booking_ranks or ()),
        force_no_alternatives=bool(config.force_no_alternatives),
    )


def audit(
    db: Session,
    *,
    action: str,
    trip_id: str | None = None,
    run_id: str | None = None,
    correlation_id: str = "",
    actor: str = "orchestrator",
    entity_type: str = "",
    entity_id: str = "",
    data: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            trip_id=trip_id,
            run_id=run_id,
            correlation_id=correlation_id,
            actor=actor,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            data=data or {},
        )
    )
    db.flush()


class Orchestrator:
    def __init__(self, db: Session, run: RecoveryRun) -> None:
        self.db = db
        self.run = run
        self.trip: Trip = db.get(Trip, run.trip_id)
        self.event: DisruptionEvent = db.get(DisruptionEvent, run.disruption_event_id)
        self.rules = PolicyRules.from_model(self.trip.policy)
        self.config = _demo_config(db)
        self.flights = build_flight_provider(_failure_script(self.config))
        self.hotels = build_hotel_provider(fail_updates=bool(self.config.hotel_update_fails))
        self.notifier = build_notification_provider(fail=bool(self.config.notification_fails))
        self.writer = get_writer()
        self.agents = get_recovery_agents()
        self._sequence = len(run.steps)

    def record_agent_result(self, result: AgentResult, input_data: dict) -> AgentRun:
        record = AgentRun(
            run_id=self.run.id,
            task=result.task,
            provider=result.provider,
            model=result.model,
            status="FALLBACK" if result.used_fallback else "COMPLETED",
            used_fallback=result.used_fallback,
            latency_ms=result.latency_ms,
            input_data=input_data,
            output_data=result.output,
            error=result.error,
        )
        self.db.add(record)
        self.db.commit()
        audit(
            self.db,
            action=f"agent.{result.task.lower()}",
            trip_id=self.trip.id,
            run_id=self.run.id,
            correlation_id=self.run.correlation_id,
            actor=f"agent:{result.provider}",
            entity_type="agent_run",
            entity_id=record.id,
            data={
                "task": result.task,
                "model": result.model,
                "used_fallback": result.used_fallback,
                "latency_ms": result.latency_ms,
            },
        )
        self.db.commit()
        self.publish(
            "agent.completed",
            {
                "run_id": self.run.id,
                "agent_run_id": record.id,
                "task": result.task,
                "used_fallback": result.used_fallback,
            },
        )
        return record

    # ------------------------------------------------------------------ plumbing
    def pause(self, factor: float = 1.0) -> None:
        delay = settings.step_pause_seconds * float(self.config.latency_multiplier or 1.0) * factor
        if delay > 0:
            time.sleep(delay)

    def publish(self, event_type: str, payload: dict) -> None:
        bus.publish(self.trip.code, event_type, payload)

    def set_state(self, target: RunState, *, failure_reason: str = "") -> None:
        current = RunState(self.run.state)
        assert_transition(current, target)
        self.run.state = target.value
        if failure_reason:
            self.run.failure_reason = failure_reason
        self.db.flush()
        audit(
            self.db,
            action="run.state_changed",
            trip_id=self.trip.id,
            run_id=self.run.id,
            correlation_id=self.run.correlation_id,
            entity_type="recovery_run",
            entity_id=self.run.id,
            data={"from": current.value, "to": target.value, "reason": failure_reason},
        )
        self.db.commit()
        self.publish("run.state", {"run_id": self.run.id, "state": target.value, "reason": failure_reason})

    def begin_step(self, key: str, title: str, detail: dict | None = None) -> RecoveryStep:
        self._sequence += 1
        step = RecoveryStep(
            run_id=self.run.id,
            sequence=self._sequence,
            key=key,
            title=title,
            status=StepStatus.RUNNING.value,
            detail=detail or {},
        )
        self.db.add(step)
        self.db.commit()
        self.publish("step.started", step_json(step))
        return step

    def end_step(
        self,
        step: RecoveryStep,
        status: StepStatus,
        message: str,
        detail: dict | None = None,
    ) -> None:
        step.status = status.value
        step.message = message
        step.ended_at = _now()
        if detail is not None:
            merged = dict(step.detail or {})
            merged.update(detail)
            step.detail = merged
        self.db.commit()
        audit(
            self.db,
            action=f"step.{step.key}",
            trip_id=self.trip.id,
            run_id=self.run.id,
            correlation_id=self.run.correlation_id,
            entity_type="recovery_step",
            entity_id=step.id,
            data={"status": status.value, "message": message},
        )
        self.db.commit()
        self.publish("step.finished", step_json(step))

    def add_manual_action(self, action: str) -> None:
        actions = list(self.run.manual_actions or [])
        actions.append({"action": action, "raised_at": _now().isoformat(), "resolved": False})
        self.run.manual_actions = actions
        self.db.commit()

    # -------------------------------------------------------------- trip anatomy
    def target_flight(self) -> Flight | None:
        """The leg that must be replaced."""
        if self.event.type == DisruptionType.MISSED_CONNECTION.value:
            outbound_id = (self.event.detail or {}).get("outbound_flight_id")
            if outbound_id:
                return self.db.get(Flight, outbound_id)
        return self.db.get(Flight, self.event.flight_id) if self.event.flight_id else None

    def inbound_flight(self) -> Flight | None:
        if self.event.type == DisruptionType.MISSED_CONNECTION.value and self.event.flight_id:
            return self.db.get(Flight, self.event.flight_id)
        return None

    def downstream_flights(self, target: Flight) -> list[Flight]:
        return [
            f
            for f in sorted(self.trip.flights, key=lambda f: f.sequence)
            if f.sequence >= target.sequence and not f.is_replacement
        ]

    def final_arrival(self) -> datetime:
        live = [f for f in self.trip.flights if not f.is_replacement]
        last = max(live, key=lambda f: f.sequence)
        return as_utc(last.scheduled_arrival)

    def build_context(self, target: Flight) -> tuple[TripContext, datetime]:
        inbound = self.inbound_flight()
        if inbound is not None:
            ground = (
                self.rules.minimum_connection_minutes
                + terminal_transfer_minutes(
                    inbound.destination,
                    target.origin,
                    inbound.destination_terminal,
                    target.origin_terminal,
                )
                + self.rules.safety_buffer_minutes
            )
            ready_at = as_utc(inbound.estimated_arrival)
        else:
            ground = CANCELLATION_GROUND_MINUTES
            ready_at = max(_now(), as_utc(target.estimated_departure) - timedelta(hours=3))
        earliest = ready_at + timedelta(minutes=ground)
        ctx = TripContext(
            origin=target.origin,
            destination=self.trip.destination,
            original_arrival=self.final_arrival(),
            earliest_departure=earliest,
        )
        return ctx, earliest

    # =========================================================== main entry point
    def execute(self) -> RecoveryRun:
        try:
            self._execute()
        except Exception as exc:  # pragma: no cover - defensive
            log.exception("Recovery run %s crashed", self.run.id)
            self.db.rollback()
            self.run = self.db.get(RecoveryRun, self.run.id)
            self.run.state = RunState.FAILED.value
            self.run.failure_reason = f"Unhandled error: {exc}"
            self.run.ended_at = _now()
            self.db.commit()
            self.publish("run.finished", run_json(self.run))
        return self.run

    def _execute(self) -> None:
        target = self.target_flight()
        if target is None:
            self.set_state(RunState.FAILED, failure_reason="Disruption is not linked to a flight.")
            self.finish()
            return

        # 1 - impact ---------------------------------------------------------
        step = self.begin_step("impact", "Identify affected bookings")
        self.pause()
        affected = self.downstream_flights(target)
        hotels = list(self.trip.hotels)
        for hotel in hotels:
            self._ensure_hotel_registered(hotel)
        impact = {
            "affected_flights": [
                {
                    "id": f.id,
                    "label": f"{f.carrier}{f.flight_number}",
                    "route": f"{f.origin}-{f.destination}",
                    "status": f.status,
                }
                for f in affected
            ],
            "affected_hotels": [
                {"id": h.id, "name": h.hotel_name, "ref": h.provider_ref, "city": h.city}
                for h in hotels
            ],
            "replace_leg": f"{target.origin}-{target.destination}",
        }
        disruption_facts = self._disruption_facts(target)
        baseline = self.writer.explain_disruption(disruption_facts)
        agent_input = {
            "disruption": {**disruption_facts, "baseline_explanation": baseline},
            **impact,
            "trip": {
                "code": self.trip.code,
                "origin": self.trip.origin,
                "destination": self.trip.destination,
                "purpose": self.trip.purpose,
            },
        }
        impact_result = self.agents.analyze_impact(agent_input)
        self.record_agent_result(impact_result, agent_input)
        self.run.explanation = impact_result.output["summary"]
        self.db.commit()
        self.end_step(
            step,
            StepStatus.OK,
            f"{len(affected)} flight(s) and {len(hotels)} hotel booking(s) affected.",
            impact,
        )

        # 2 - search ---------------------------------------------------------
        self.set_state(RunState.SEARCHING)
        ctx, earliest = self.build_context(target)
        step = self.begin_step(
            "search",
            f"Search alternatives {ctx.origin} to {ctx.destination}",
            {
                "earliest_departure": earliest.isoformat(),
                "provider": getattr(self.flights, "name", "unknown"),
            },
        )
        self.pause(1.5)
        request = SearchRequest(
            origin=ctx.origin,
            destination=ctx.destination,
            earliest_departure=earliest,
            latest_arrival=ctx.original_arrival
            + timedelta(minutes=self.rules.max_arrival_delay_minutes),
            cabin=self.rules.min_cabin,
            passengers=1,
            max_results=25,
            reference_departure=as_utc(target.scheduled_departure),
            reference_arrival=as_utc(target.scheduled_arrival),
        )
        try:
            offers = self.flights.search(request)
        except ProviderError as exc:
            self.end_step(step, StepStatus.FAILED, f"Search failed: {exc}")
            self.set_state(RunState.FAILED_NO_OPTIONS, failure_reason=str(exc))
            self.notify_failure(target)
            self.finish()
            return

        self.run.offers_seen = len(offers)
        self.db.commit()
        self.end_step(
            step,
            StepStatus.OK if offers else StepStatus.WARN,
            f"{len(offers)} alternative itineraries returned.",
            {"count": len(offers)},
        )

        if not offers:
            self.set_state(RunState.FILTERING)
            self.set_state(RunState.FAILED_NO_OPTIONS, failure_reason="Provider returned no alternatives.")
            self.notify_failure(target)
            self.finish()
            return

        # 3 - filter ---------------------------------------------------------
        self.set_state(RunState.FILTERING)
        step = self.begin_step("filter", "Apply traveller policy")
        self.pause()
        valid: list[FlightOffer] = []
        records: dict[str, OfferRecord] = {}
        rejection_tally: dict[str, int] = {}
        for offer in offers:
            verdict = evaluate_offer(offer, self.rules, ctx)
            record = OfferRecord(
                run_id=self.run.id,
                offer_id=offer.offer_id,
                valid=verdict.valid,
                rejections=[r.to_dict() for r in verdict.rejections],
                payload=offer.to_dict(),
                breakdown={"policy_facts": verdict.facts},
                outcome="VALID" if verdict.valid else "REJECTED_BY_POLICY",
            )
            self.db.add(record)
            records[offer.offer_id] = record
            if verdict.valid:
                valid.append(offer)
            for rejection in verdict.rejections:
                rejection_tally[rejection.code] = rejection_tally.get(rejection.code, 0) + 1
        self.run.offers_valid = len(valid)
        self.db.commit()
        self.end_step(
            step,
            StepStatus.OK if valid else StepStatus.WARN,
            f"{len(valid)} of {len(offers)} options passed policy.",
            {"valid": len(valid), "rejected": len(offers) - len(valid), "reasons": rejection_tally},
        )

        if not valid:
            self.set_state(RunState.FAILED_NO_OPTIONS, failure_reason="No alternative satisfied the traveller policy.")
            self.notify_failure(target)
            self.finish()
            return

        # 4 - rank -----------------------------------------------------------
        self.set_state(RunState.RANKING)
        step = self.begin_step("rank", "Rank options by cost, arrival, stops, airline and risk")
        self.pause()
        scored = rank_offers(valid, self.rules, ctx)
        for item in scored:
            record = records[item.offer.offer_id]
            record.rank = item.rank
            record.score = item.score
            record.breakdown = {**(record.breakdown or {}), **item.breakdown}
            record.payload = item.offer.to_dict()
        self.db.commit()
        top = [offer_json(records[s.offer.offer_id]) for s in scored[:3]]
        option_input = {
            "trip": {
                "code": self.trip.code,
                "destination": self.trip.destination,
                "purpose": self.trip.purpose,
            },
            "impact_summary": self.run.explanation,
            "options": [
                {
                    "offer_id": item.offer.offer_id,
                    "label": self._label(item.offer),
                    "rank": item.rank,
                    "score": item.score,
                    "price": item.offer.price,
                    "currency": item.offer.currency,
                    "stops": item.offer.stops,
                    "arrival_delay_minutes": minutes_between(
                        ctx.original_arrival, item.offer.arrival
                    ),
                    "score_breakdown": item.breakdown,
                    "policy": "PASS",
                }
                for item in scored[:5]
            ],
        }
        advice_result = self.agents.advise_options(option_input)
        self.record_agent_result(advice_result, option_input)
        explanations = {
            item["offer_id"]: item
            for item in advice_result.output.get("option_explanations", [])
        }
        recommended_id = advice_result.output["recommended_offer_id"]
        for item in scored:
            record = records[item.offer.offer_id]
            record.breakdown = {
                **(record.breakdown or {}),
                "agent_advice": explanations.get(item.offer.offer_id),
                "agent_recommended": item.offer.offer_id == recommended_id,
            }
        self.db.commit()
        top = [offer_json(records[s.offer.offer_id]) for s in scored[:3]]
        self.end_step(
            step,
            StepStatus.OK,
            advice_result.output["summary"],
            {
                "top_three": [t["offer_id"] for t in top],
                "recommended_offer_id": recommended_id,
                "agent_provider": advice_result.provider,
                "agent_fallback": advice_result.used_fallback,
            },
        )
        self.publish("offers.ranked", {"run_id": self.run.id, "top_three": top})

        # 5-7 - revalidate, book, fall back ----------------------------------
        self.set_state(RunState.REVALIDATING)
        booked = self.attempt_candidates(scored, records, ctx, target)
        if booked is None:
            if RunState(self.run.state) not in {RunState.AWAITING_APPROVAL}:
                self.set_state(
                    RunState.FAILED_NO_OPTIONS,
                    failure_reason=self.run.failure_reason or "Every candidate failed revalidation or booking.",
                )
                self.notify_failure(target)
                self.finish()
            return

        self.after_booking(booked, target)

    # ------------------------------------------------------- candidate attempts
    def attempt_candidates(
        self,
        scored: list[ScoredOffer],
        records: dict[str, OfferRecord],
        ctx: TripContext,
        target: Flight,
    ) -> Booking | None:
        limit = settings.max_candidates_to_attempt
        for candidate in scored[:limit]:
            offer = candidate.offer
            record = records[offer.offer_id]

            # -- revalidate ---------------------------------------------------
            if RunState(self.run.state) != RunState.REVALIDATING:
                self.set_state(RunState.REVALIDATING)
            step = self.begin_step(
                "revalidate",
                f"Revalidate rank {candidate.rank}: {self._label(offer)}",
                {"offer_id": offer.offer_id, "rank": candidate.rank},
            )
            self.pause()
            try:
                result = self.flights.revalidate(offer.offer_id, attempt_rank=candidate.rank)
            except ProviderError as exc:
                record.outcome = "REVALIDATION_ERROR"
                self.db.commit()
                self.end_step(step, StepStatus.FAILED, f"Revalidation error: {exc}")
                continue

            if not result.available:
                record.outcome = "REVALIDATION_FAILED"
                self.db.commit()
                self.end_step(
                    step,
                    StepStatus.FAILED,
                    result.reason or "No longer available.",
                    {"available": False},
                )
                self.publish(
                    "candidate.rejected",
                    {"run_id": self.run.id, "offer_id": offer.offer_id, "reason": result.reason},
                )
                continue

            if abs(result.price_changed_pct) > settings.revalidation_price_tolerance_pct:
                record.outcome = "PRICE_MOVED"
                self.db.commit()
                self.end_step(
                    step,
                    StepStatus.FAILED,
                    f"Price moved {result.price_changed_pct:+.2f}%, beyond the "
                    f"{settings.revalidation_price_tolerance_pct:.0f}% tolerance.",
                    {"price": result.price},
                )
                continue

            offer.price = result.price
            offer.seats_available = result.seats_available
            record.payload = offer.to_dict()

            recheck = evaluate_offer(offer, self.rules, ctx)
            if not recheck.valid:
                record.outcome = "POLICY_FAILED_AFTER_REPRICE"
                record.rejections = [r.to_dict() for r in recheck.rejections]
                self.db.commit()
                self.end_step(
                    step,
                    StepStatus.FAILED,
                    "Repriced fare no longer clears policy: "
                    + "; ".join(r.message for r in recheck.rejections),
                )
                continue

            self.end_step(
                step,
                StepStatus.OK,
                f"Confirmed at {offer.currency} {offer.price:,.0f} "
                f"({result.price_changed_pct:+.2f}%), {result.seats_available} seat(s) left.",
                {"price": offer.price, "price_changed_pct": result.price_changed_pct},
            )

            # -- approval gate -------------------------------------------------
            if requires_approval(offer, self.rules):
                self.run.selected_offer_id = offer.offer_id
                self.db.commit()
                gate = self.begin_step(
                    "approval",
                    f"Hold for approval: {self._label(offer)}",
                    {"offer_id": offer.offer_id, "price": offer.price},
                )
                self.end_step(
                    gate,
                    StepStatus.WARN,
                    (
                        "The traveller asked to approve every booking."
                        if self.rules.require_traveller_consent
                        else f"{offer.currency} {offer.price:,.0f} is above the "
                        f"{offer.currency} {self.rules.auto_rebook_max_price:,.0f} auto-rebooking limit."
                    ),
                )
                self.set_state(RunState.AWAITING_APPROVAL)
                self.publish(
                    "approval.required",
                    {"run_id": self.run.id, "offer": offer.to_dict(), "rank": candidate.rank},
                )
                return None

            booking = self.book_offer(offer, candidate.rank, record)
            if booking is not None:
                return booking

        return None

    def book_offer(self, offer: FlightOffer, rank: int, record: OfferRecord) -> Booking | None:
        self.set_state(RunState.BOOKING)
        for attempt in range(1, settings.booking_max_attempts_per_offer + 1):
            key = idempotency.make_key("booking", self.run.id, offer.offer_id)
            step = self.begin_step(
                "book",
                f"Book {self._label(offer)} (attempt {attempt})",
                {"offer_id": offer.offer_id, "idempotency_key": key, "attempt": attempt},
            )
            self.pause()
            self.run.attempts += 1
            self.db.commit()
            try:
                result = self.flights.book(
                    offer.offer_id,
                    passenger={
                        "full_name": self.trip.traveller.full_name,
                        "email": self.trip.traveller.email,
                        "phone_number": self.trip.traveller.phone,
                    },
                    idempotency_key=key,
                    attempt_rank=rank,
                )
            except TransientProviderError as exc:
                self.end_step(
                    step,
                    StepStatus.WARN,
                    f"Transient failure: {exc}. Retrying with the same idempotency key.",
                    {"error_code": exc.code},
                )
                self.pause()
                continue
            except ProviderError as exc:
                record.outcome = "BOOKING_FAILED"
                self.db.commit()
                self.end_step(step, StepStatus.FAILED, f"Booking rejected: {exc}", {"error_code": exc.code})
                self._record_failed_booking(offer, key, attempt, str(exc))
                self.publish(
                    "candidate.rejected",
                    {"run_id": self.run.id, "offer_id": offer.offer_id, "reason": str(exc)},
                )
                return None

            booking = Booking(
                run_id=self.run.id,
                trip_id=self.trip.id,
                offer_id=offer.offer_id,
                idempotency_key=key,
                status="CONFIRMED",
                provider_ref=result.provider_ref,
                price=result.price,
                currency=result.currency,
                attempt=attempt,
            )
            self.db.add(booking)
            try:
                self.db.commit()
            except IntegrityError:
                self.db.rollback()
                booking = (
                    self.db.query(Booking).filter(Booking.idempotency_key == key).one()
                )
            record.outcome = "BOOKED"
            self.run.selected_offer_id = offer.offer_id
            self.db.commit()
            self.end_step(
                step,
                StepStatus.OK,
                f"Confirmed. Reference {result.provider_ref}, PNR {result.pnr}."
                + (" (idempotent replay)" if result.idempotent_replay else ""),
                {
                    "provider_ref": result.provider_ref,
                    "pnr": result.pnr,
                    "price": result.price,
                    "idempotent_replay": result.idempotent_replay,
                },
            )
            return booking

        record.outcome = "BOOKING_FAILED"
        self.db.commit()
        return None

    def _record_failed_booking(self, offer: FlightOffer, key: str, attempt: int, error: str) -> None:
        self.db.add(
            Booking(
                run_id=self.run.id,
                trip_id=self.trip.id,
                offer_id=offer.offer_id,
                idempotency_key=f"{key}:failed:{attempt}",
                status="FAILED",
                price=offer.price,
                currency=offer.currency,
                attempt=attempt,
                error=error,
            )
        )
        self.db.commit()

    # ------------------------------------------------------------ post booking
    def after_booking(self, booking: Booking, target: Flight) -> None:
        self.set_state(RunState.BOOKED)
        record = (
            self.db.query(OfferRecord)
            .filter(OfferRecord.run_id == self.run.id, OfferRecord.offer_id == booking.offer_id)
            .one()
        )
        offer = offer_from_dict(record.payload)

        step = self.begin_step("itinerary", "Rewrite the itinerary")
        self.pause()
        replaced = self.apply_itinerary(offer, target, booking)
        self.run.explanation = "\n\n".join(
            filter(
                None,
                [
                    self.run.explanation,
                    self.writer.explain_choice(
                        {
                            "offer_label": self._label(offer),
                            "price": offer.price,
                            "currency": offer.currency,
                            "stops": offer.stops,
                            "arrival_delay_minutes": minutes_between(
                                self.final_arrival_original(), offer.arrival
                            ),
                            "score": record.score,
                            "valid_count": self.run.offers_valid,
                            "total_count": self.run.offers_seen,
                        }
                    ),
                ],
            )
        )
        self.db.commit()
        self.end_step(
            step,
            StepStatus.OK,
            f"{len(replaced)} leg(s) replaced by {self._label(offer)}.",
            {"new_segments": [s.to_dict() for s in offer.segments]},
        )
        self.publish("trip.updated", trip_json(self.trip))

        hotel_ok = self.update_hotels(offer)
        self.send_success_notification(offer, booking, hotel_ok)

        if hotel_ok:
            self.trip.status = TripStatus.RECOVERED.value
            self.db.commit()
            self.set_state(RunState.COMPLETED)
        else:
            self.trip.status = TripStatus.NEEDS_ATTENTION.value
            self.db.commit()
            self.set_state(
                RunState.PARTIAL_SUCCESS,
                failure_reason="Flight rebooked but the hotel change did not go through.",
            )
        self.finish()

    def final_arrival_original(self) -> datetime:
        original = [f for f in self.trip.flights if not f.is_replacement]
        last = max(original, key=lambda f: f.sequence)
        return as_utc(last.scheduled_arrival)

    def apply_itinerary(self, offer: FlightOffer, target: Flight, booking: Booking) -> list[Flight]:
        replaced = self.downstream_flights(target)
        for flight in replaced:
            flight.status = FlightStatus.REBOOKED.value
        sequence = max(f.sequence for f in self.trip.flights)
        for segment in offer.segments:
            sequence += 1
            self.db.add(
                Flight(
                    trip_id=self.trip.id,
                    sequence=sequence,
                    carrier=segment.carrier,
                    flight_number=segment.flight_number.replace(segment.carrier, "", 1),
                    origin=segment.origin,
                    destination=segment.destination,
                    origin_terminal=segment.origin_terminal,
                    destination_terminal=segment.destination_terminal,
                    origin_tz=target.origin_tz,
                    destination_tz=target.destination_tz,
                    scheduled_departure=as_utc(segment.departure),
                    scheduled_arrival=as_utc(segment.arrival),
                    estimated_departure=as_utc(segment.departure),
                    estimated_arrival=as_utc(segment.arrival),
                    status=FlightStatus.SCHEDULED.value,
                    cabin=offer.cabin,
                    fare_amount=offer.price if segment is offer.segments[0] else 0.0,
                    currency=offer.currency,
                    # Provider booking references may be longer than an airline
                    # PNR. Keep the legacy field within its schema limit.
                    pnr=booking.provider_ref[:12],
                    is_replacement=True,
                    replaces_flight_id=target.id,
                )
            )
        self.db.commit()
        self.db.refresh(self.trip)
        return replaced

    # ------------------------------------------------------------------- hotels
    def _ensure_hotel_registered(self, hotel: HotelBooking) -> None:
        register_booking(
            HotelBookingView(
                provider_ref=hotel.provider_ref,
                hotel_name=hotel.hotel_name,
                city=hotel.city,
                check_in=hotel.check_in,
                check_out=hotel.check_out,
                expected_arrival=as_utc(hotel.expected_arrival),
                status=hotel.status,
            )
        )

    def update_hotels(self, offer: FlightOffer) -> bool:
        hotels = list(self.trip.hotels)
        if not hotels:
            return True
        if not self.rules.auto_hotel_update_enabled:
            step = self.begin_step("hotel", "Update hotel bookings")
            self.end_step(step, StepStatus.SKIPPED, "Automatic hotel updates are switched off in policy.")
            return True

        self.set_state(RunState.UPDATING_HOTEL)
        all_ok = True
        new_arrival = offer.arrival + timedelta(minutes=HOTEL_TRANSFER_MINUTES)
        for hotel in hotels:
            self._ensure_hotel_registered(hotel)
            step = self.begin_step(
                "hotel",
                f"Update {hotel.hotel_name}",
                {"provider_ref": hotel.provider_ref},
            )
            self.pause()
            key = idempotency.make_key("hotel", self.run.id, hotel.provider_ref)
            note = (
                f"Traveller now arrives {new_arrival.strftime('%d %b %H:%M')} UTC on "
                f"{self._label(offer)}. Hold the room for late arrival."
            )
            new_check_in = new_arrival.date()
            try:
                result = self.hotels.update_arrival(
                    hotel.provider_ref,
                    new_check_in=new_check_in,
                    new_expected_arrival=new_arrival,
                    note=note,
                    idempotency_key=key,
                )
            except ProviderError as exc:
                result = None
                error = str(exc)
            else:
                error = result.error

            if result is not None and result.status == "UPDATED":
                hotel.expected_arrival = new_arrival
                hotel.check_in = new_check_in
                hotel.status = "MODIFIED"
                hotel.last_note = note
                self.run.hotel_updated = True
                self.db.commit()
                self.end_step(
                    step,
                    StepStatus.OK,
                    f"Late arrival confirmed for {new_arrival.strftime('%d %b %H:%M')} UTC."
                    + (" (idempotent replay)" if result.idempotent_replay else ""),
                    {"check_in": new_check_in.isoformat(), "note": note},
                )
            else:
                all_ok = False
                hotel.status = "UPDATE_FAILED"
                hotel.last_note = error or "Hotel update failed."
                self.db.commit()
                self.end_step(
                    step,
                    StepStatus.FAILED,
                    error or "Hotel update failed.",
                    {"requires_manual_action": True},
                )
                self.add_manual_action(
                    f"Call {hotel.hotel_name} ({hotel.provider_ref}) to confirm late arrival at "
                    f"{new_arrival.strftime('%d %b %H:%M')} UTC."
                )
                self.publish(
                    "hotel.failed",
                    {"run_id": self.run.id, "hotel": hotel.hotel_name, "error": error},
                )
        return all_ok

    # ------------------------------------------------------------ notifications
    def _disruption_facts(self, target: Flight) -> dict:
        detail = self.event.detail or {}
        inbound = self.inbound_flight()
        return {
            "type": self.event.type,
            "flight_label": detail.get("inbound_flight") or detail.get("flight") or "your flight",
            "next_flight_label": detail.get("outbound_flight")
            or f"{target.carrier}{target.flight_number}",
            "delay_minutes": detail.get("delay_minutes", 0),
            "threshold_minutes": detail.get("threshold_minutes", settings.delay_disruption_threshold_minutes),
            "arrival_local": as_utc(inbound.estimated_arrival).strftime("%H:%M UTC")
            if inbound
            else "",
            "connection": detail.get("connection", {}),
        }

    def send_success_notification(self, offer: FlightOffer, booking: Booking, hotel_ok: bool) -> None:
        self.set_state(RunState.NOTIFYING)
        step = self.begin_step("notify", "Notify the traveller")
        self.pause()
        hotel = self.trip.hotels[0] if self.trip.hotels else None
        facts = {
            "traveller_name": self.trip.traveller.full_name,
            "trip_code": self.trip.code,
            "outcome": "COMPLETED" if hotel_ok else "PARTIAL_SUCCESS",
            "disruption_summary": self.run.explanation.split("\n\n")[0],
            "offer_label": self._label(offer),
            "departure_local": offer.departure.strftime("%d %b %H:%M UTC"),
            "arrival_local": offer.arrival.strftime("%d %b %H:%M UTC"),
            "arrival_delay_minutes": minutes_between(self.final_arrival_original(), offer.arrival),
            "booking_ref": booking.provider_ref,
            "hotel_name": hotel.hotel_name if hotel else "",
            "hotel_error": (hotel.last_note if hotel and not hotel_ok else ""),
            "hotel_line": (
                f"Your stay at {hotel.hotel_name} has been updated for the later arrival."
                if hotel and hotel_ok
                else ""
            ),
        }
        subject, body = self.writer.compose_notification(facts)
        self._deliver(step, subject, body)

    def notify_failure(self, target: Flight) -> None:
        step = self.begin_step("notify", "Escalate to the traveller and the desk")
        self.pause()
        facts = {
            "traveller_name": self.trip.traveller.full_name,
            "trip_code": self.trip.code,
            "outcome": "FAILED_NO_OPTIONS",
            "disruption_summary": self.run.explanation or self.event.headline,
            "total_count": self.run.offers_seen,
        }
        subject, body = self.writer.compose_notification(facts)
        self.add_manual_action(
            "No policy-valid alternative found. A travel counsellor must contact the traveller."
        )
        self._deliver(step, subject, body)

    def _deliver(self, step: RecoveryStep, subject: str, body: str) -> None:
        key = idempotency.make_key("notify", self.run.id, self.run.state)
        try:
            result = self.notifier.send(
                channel="email",
                recipient=self.trip.traveller.email,
                subject=subject,
                body=body,
                idempotency_key=key,
            )
        except ProviderError as exc:
            self.end_step(step, StepStatus.FAILED, f"Notification failed: {exc}")
            self.add_manual_action("Notification failed to send; contact the traveller by phone.")
            return

        note = Notification(
            trip_id=self.trip.id,
            run_id=self.run.id,
            channel=result.channel,
            recipient=result.recipient,
            subject=subject,
            body=body,
            status=result.status,
            generated_by=self.writer.name,
        )
        self.db.add(note)
        if result.status == "SENT":
            self.run.notified = True
        self.db.commit()

        if result.status == "SENT":
            self.end_step(step, StepStatus.OK, f"Sent to {result.recipient}.", {"subject": subject})
            self.publish("notification.sent", {"run_id": self.run.id, "subject": subject, "body": body})
        else:
            self.end_step(step, StepStatus.FAILED, result.error or "Notification rejected.")
            self.add_manual_action("Notification failed to send; contact the traveller by phone.")

    # ----------------------------------------------------------------- finalise
    def finish(self) -> None:
        self.run.ended_at = _now()
        if self.run.state in {RunState.FAILED.value, RunState.FAILED_NO_OPTIONS.value}:
            self.trip.status = TripStatus.NEEDS_ATTENTION.value
        self.db.commit()
        audit(
            self.db,
            action="run.finished",
            trip_id=self.trip.id,
            run_id=self.run.id,
            correlation_id=self.run.correlation_id,
            entity_type="recovery_run",
            entity_id=self.run.id,
            data={"state": self.run.state, "duration_seconds": self.duration_seconds()},
        )
        self.db.commit()
        self.publish("run.finished", run_json(self.run, include_offers=True))
        self.publish("trip.updated", trip_json(self.trip))

    def duration_seconds(self) -> float:
        end = as_utc(self.run.ended_at) if self.run.ended_at else _now()
        return round((end - as_utc(self.run.started_at)).total_seconds(), 2)

    @staticmethod
    def _label(offer: FlightOffer) -> str:
        return " + ".join(s.flight_number for s in offer.segments)


# --------------------------------------------------------------------- entry points
def create_run(db: Session, trip: Trip, event: DisruptionEvent) -> tuple[RecoveryRun, bool]:
    """Idempotent: one recovery run per disruption event."""
    key = idempotency.make_key("recovery", event.id)
    existing = (
        db.query(RecoveryRun).filter(RecoveryRun.idempotency_key == key).one_or_none()
    )
    if existing is not None:
        return existing, False

    run = RecoveryRun(
        trip_id=trip.id,
        disruption_event_id=event.id,
        idempotency_key=key,
        state=RunState.DETECTED.value,
    )
    db.add(run)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return db.query(RecoveryRun).filter(RecoveryRun.idempotency_key == key).one(), False

    audit(
        db,
        action="run.created",
        trip_id=trip.id,
        run_id=run.id,
        correlation_id=run.correlation_id,
        entity_type="recovery_run",
        entity_id=run.id,
        data={"disruption": event.type, "headline": event.headline},
    )
    db.commit()
    bus.publish(trip.code, "run.created", run_json(run))
    return run, True


def execute_run(run_id: str) -> None:
    """Background worker entry point. Owns its own session."""
    db = SessionLocal()
    try:
        run = db.get(RecoveryRun, run_id)
        if run is None:
            return
        if run.state != RunState.DETECTED.value:
            log.info("Run %s already past DETECTED (%s); not re-running", run_id, run.state)
            return
        Orchestrator(db, run).execute()
    finally:
        db.close()


def approve_run(run_id: str) -> None:
    """Resume a run that was held at the automation limit."""
    db = SessionLocal()
    try:
        run = db.get(RecoveryRun, run_id)
        if run is None or run.state != RunState.AWAITING_APPROVAL.value:
            return
        orchestrator = Orchestrator(db, run)
        target = orchestrator.target_flight()
        record = (
            db.query(OfferRecord)
            .filter(OfferRecord.run_id == run.id, OfferRecord.offer_id == run.selected_offer_id)
            .one_or_none()
        )
        if target is None or record is None:
            run.state = RunState.FAILED.value
            run.failure_reason = "Approved offer is no longer available."
            db.commit()
            return
        offer = offer_from_dict(record.payload)
        # Rebuild provider cache so the offer id resolves.
        ctx, earliest = orchestrator.build_context(target)
        orchestrator.flights.search(
            SearchRequest(
                origin=ctx.origin,
                destination=ctx.destination,
                earliest_departure=earliest,
                latest_arrival=ctx.original_arrival + timedelta(days=2),
                reference_departure=as_utc(target.scheduled_departure),
            )
        )
        try:
            result = orchestrator.flights.revalidate(
                offer.offer_id, attempt_rank=max(record.rank, 1)
            )
        except ProviderError as exc:
            record.outcome = "REVALIDATION_ERROR"
            run.failure_reason = f"That option could not be rechecked: {exc}"
            db.commit()
            orchestrator.publish(
                "candidate.rejected",
                {"run_id": run.id, "offer_id": offer.offer_id, "reason": run.failure_reason},
            )
            return
        if not result.available:
            record.outcome = "REVALIDATION_FAILED"
            run.failure_reason = result.reason or "That option is no longer available."
            db.commit()
            orchestrator.publish(
                "candidate.rejected",
                {"run_id": run.id, "offer_id": offer.offer_id, "reason": run.failure_reason},
            )
            return
        if abs(result.price_changed_pct) > settings.revalidation_price_tolerance_pct:
            record.outcome = "PRICE_MOVED"
            run.failure_reason = "The fare changed too much. Please choose another option."
            db.commit()
            orchestrator.publish(
                "candidate.rejected",
                {"run_id": run.id, "offer_id": offer.offer_id, "reason": run.failure_reason},
            )
            return
        offer.price = result.price
        offer.seats_available = result.seats_available
        record.payload = offer.to_dict()
        verdict = evaluate_offer(offer, orchestrator.rules, ctx)
        if not verdict.valid:
            record.outcome = "POLICY_FAILED_AFTER_REPRICE"
            record.rejections = [item.to_dict() for item in verdict.rejections]
            run.failure_reason = "That option no longer fits your travel rules."
            db.commit()
            orchestrator.publish(
                "candidate.rejected",
                {"run_id": run.id, "offer_id": offer.offer_id, "reason": run.failure_reason},
            )
            return
        audit(
            db,
            action="run.approved",
            trip_id=run.trip_id,
            run_id=run.id,
            correlation_id=run.correlation_id,
            actor="human",
            data={"offer_id": offer.offer_id},
        )
        db.commit()
        booking = orchestrator.book_offer(offer, record.rank, record)
        if booking is None:
            orchestrator.set_state(
                RunState.FAILED_NO_OPTIONS, failure_reason="Approved option could not be booked."
            )
            orchestrator.notify_failure(target)
            orchestrator.finish()
            return
        orchestrator.after_booking(booking, target)
    finally:
        db.close()


def retry_hotel(run_id: str) -> None:
    """Retry only the hotel leg of a partially successful run."""
    db = SessionLocal()
    try:
        run = db.get(RecoveryRun, run_id)
        if run is None or run.state != RunState.PARTIAL_SUCCESS.value:
            return
        orchestrator = Orchestrator(db, run)
        record = (
            db.query(OfferRecord)
            .filter(OfferRecord.run_id == run.id, OfferRecord.offer_id == run.selected_offer_id)
            .one_or_none()
        )
        if record is None:
            return
        offer = offer_from_dict(record.payload)
        audit(
            db,
            action="run.hotel_retry",
            trip_id=run.trip_id,
            run_id=run.id,
            correlation_id=run.correlation_id,
            actor="human",
        )
        db.commit()
        ok = orchestrator.update_hotels(offer)
        if ok:
            actions = []
            for action in run.manual_actions or []:
                actions.append({**action, "resolved": True})
            run.manual_actions = actions
            orchestrator.trip.status = TripStatus.RECOVERED.value
            db.commit()
            orchestrator.set_state(RunState.COMPLETED)
        else:
            orchestrator.set_state(RunState.PARTIAL_SUCCESS)
        orchestrator.finish()
    finally:
        db.close()
