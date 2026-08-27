"""Prose layer.

Hard rule for this system: AI never decides anything. It only turns facts that
were already computed deterministically into readable English. Every number in
the output is passed in; the model is not asked to compute or choose.
If the model is unavailable the template writer is used, so behaviour degrades
to deterministic text rather than failing.
"""
from __future__ import annotations

import logging
from typing import Protocol

from app.config import settings

log = logging.getLogger(__name__)


def _fmt_money(amount: float, currency: str) -> str:
    return f"{currency} {amount:,.0f}"


class Writer(Protocol):
    name: str

    def explain_disruption(self, facts: dict) -> str: ...

    def explain_choice(self, facts: dict) -> str: ...

    def compose_notification(self, facts: dict) -> tuple[str, str]: ...


class TemplateWriter:
    """Deterministic, dependency-free, always available."""

    name = "template"

    def explain_disruption(self, facts: dict) -> str:
        kind = facts.get("type")
        flight = facts.get("flight_label", "your flight")
        if kind == "CANCELLATION":
            return (
                f"{flight} has been cancelled by the airline. Every downstream booking on this "
                f"trip is now at risk, so recovery has started automatically."
            )
        if kind == "MAJOR_DELAY":
            return (
                f"{flight} is running {facts.get('delay_minutes', 0)} minutes late, past the "
                f"{facts.get('threshold_minutes', 120)} minute threshold that triggers recovery."
            )
        conn = facts.get("connection", {})
        return (
            f"{flight} is now estimated to land at {facts.get('arrival_local', 'a later time')}, "
            f"leaving {conn.get('available_minutes', 0)} minutes before "
            f"{facts.get('next_flight_label', 'the connecting flight')} departs. That connection "
            f"needs {conn.get('required_minutes', 0)} minutes "
            f"({conn.get('minimum_connection_minutes', 0)} minimum connection + "
            f"{conn.get('terminal_transfer_minutes', 0)} terminal transfer + "
            f"{conn.get('safety_buffer_minutes', 0)} buffer), so it will be missed by "
            f"{abs(conn.get('slack_minutes', 0))} minutes."
        )

    def explain_choice(self, facts: dict) -> str:
        return (
            f"Picked {facts.get('offer_label', 'the selected option')} at "
            f"{_fmt_money(facts.get('price', 0), facts.get('currency', 'INR'))}: "
            f"{facts.get('stops', 0)} stop(s), arriving {facts.get('arrival_delay_minutes', 0)} minutes "
            f"after the original plan, scored {facts.get('score', 0):.3f} against "
            f"{facts.get('valid_count', 0)} policy-valid options out of {facts.get('total_count', 0)} searched."
        )

    def compose_notification(self, facts: dict) -> tuple[str, str]:
        name = facts.get("traveller_name", "there").split(" ")[0]
        outcome = facts.get("outcome", "COMPLETED")
        trip = facts.get("trip_code", "")
        if outcome == "PARTIAL_SUCCESS":
            subject = f"Flight rebooked - hotel still needs a change ({trip})"
            body = (
                f"Hi {name},\n\n"
                f"{facts.get('disruption_summary', '')}\n\n"
                f"You are rebooked on {facts.get('offer_label', '')}, departing "
                f"{facts.get('departure_local', '')} and arriving {facts.get('arrival_local', '')}. "
                f"Your new booking reference is {facts.get('booking_ref', '')}.\n\n"
                f"We could not update {facts.get('hotel_name', 'your hotel')} automatically: "
                f"{facts.get('hotel_error', 'the property rejected the change')}. "
                f"Our team has been alerted and will confirm your late arrival with the property.\n\n"
                f"Nothing else is needed from you right now.\n\n- Travel Concierge"
            )
            return subject, body
        if outcome in {"FAILED_NO_OPTIONS", "FAILED"}:
            subject = f"Action needed on your trip ({trip})"
            body = (
                f"Hi {name},\n\n"
                f"{facts.get('disruption_summary', '')}\n\n"
                f"We searched {facts.get('total_count', 0)} alternatives and none of them cleared "
                f"your travel policy. A travel counsellor has been paged and will call you within "
                f"15 minutes with options.\n\n- Travel Concierge"
            )
            return subject, body
        subject = f"You are rebooked - {facts.get('offer_label', 'new flight')} ({trip})"
        body = (
            f"Hi {name},\n\n"
            f"{facts.get('disruption_summary', '')}\n\n"
            f"We have already rebooked you on {facts.get('offer_label', '')}, departing "
            f"{facts.get('departure_local', '')} and arriving {facts.get('arrival_local', '')} "
            f"({facts.get('arrival_delay_minutes', 0)} minutes later than planned). "
            f"New booking reference: {facts.get('booking_ref', '')}.\n\n"
            f"{facts.get('hotel_line', '')}\n\n"
            f"No action is needed from you. Reply to this message if you would prefer a different option.\n\n"
            f"- Travel Concierge"
        )
        return subject, body


class AnthropicWriter:
    """Wraps the template writer; asks Claude to re-voice the same facts."""

    name = "anthropic"

    SYSTEM = (
        "You write short, calm traveller notifications for an airline disruption desk. "
        "You are given facts that were computed by a deterministic engine. "
        "Never invent, change or recompute a number, time, price or reference. "
        "Never add advice about compensation or legal rights. "
        "Plain sentences, no marketing language, no emoji, British English."
    )

    def __init__(self) -> None:
        self.fallback = TemplateWriter()
        self.api_key = settings.anthropic_api_key
        self.model = settings.anthropic_model
        self.base_url = settings.anthropic_base_url.rstrip("/")

    def _call(self, prompt: str, max_tokens: int = 400) -> str | None:
        if not self.api_key:
            return None
        import httpx

        try:
            response = httpx.post(
                f"{self.base_url}/v1/messages",
                headers={
                    "x-api-key": self.api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": self.model,
                    "max_tokens": max_tokens,
                    "system": self.SYSTEM,
                    "messages": [{"role": "user", "content": prompt}],
                },
                timeout=settings.ai_timeout_seconds,
            )
            if response.status_code != 200:
                log.warning("AI writer HTTP %s: %s", response.status_code, response.text[:200])
                return None
            blocks = response.json().get("content", [])
            text = "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
            return text or None
        except Exception as exc:  # pragma: no cover - network path
            log.warning("AI writer unavailable, using template: %s", exc)
            return None

    def explain_disruption(self, facts: dict) -> str:
        baseline = self.fallback.explain_disruption(facts)
        text = self._call(
            "Rewrite this disruption explanation in at most three sentences for an operations "
            f"dashboard. Keep every number identical.\n\nFacts: {facts}\n\nBaseline: {baseline}",
            max_tokens=250,
        )
        return text or baseline

    def explain_choice(self, facts: dict) -> str:
        baseline = self.fallback.explain_choice(facts)
        text = self._call(
            "Rewrite this rebooking rationale in at most two sentences. Keep every number "
            f"identical.\n\nFacts: {facts}\n\nBaseline: {baseline}",
            max_tokens=200,
        )
        return text or baseline

    def compose_notification(self, facts: dict) -> tuple[str, str]:
        subject, body = self.fallback.compose_notification(facts)
        text = self._call(
            "Rewrite this traveller message. Return the subject line on the first line, then a "
            "blank line, then the body. Keep every number, time and reference identical.\n\n"
            f"Facts: {facts}\n\nBaseline subject: {subject}\nBaseline body:\n{body}",
            max_tokens=600,
        )
        if not text or "\n" not in text:
            return subject, body
        first, _, rest = text.partition("\n")
        return first.strip() or subject, rest.strip() or body


def get_writer() -> Writer:
    if settings.ai_provider == "anthropic" and settings.anthropic_api_key:
        return AnthropicWriter()
    return TemplateWriter()
