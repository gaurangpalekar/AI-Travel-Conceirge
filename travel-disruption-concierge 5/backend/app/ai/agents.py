"""Structured reasoning agents with deterministic, schema-validated fallbacks.

Agents explain passenger impact and option trade-offs. They cannot search,
change scores, approve spend, or call a booking provider.
"""
from __future__ import annotations

import json
import logging
import time
from typing import Literal, Protocol

from pydantic import BaseModel, Field, ValidationError, model_validator

from app.config import settings

log = logging.getLogger(__name__)


class AffectedItem(BaseModel):
    type: Literal["FLIGHT", "HOTEL", "CONNECTION", "TRIP"]
    reference_id: str
    impact: str
    severity: Literal["INFO", "WARNING", "CRITICAL"]
    evidence_ids: list[str] = Field(default_factory=list)


class ImpactAnalysis(BaseModel):
    summary: str
    affected_items: list[AffectedItem]
    passenger_actions: list[str] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)


class OptionExplanation(BaseModel):
    offer_id: str
    advantages: list[str] = Field(default_factory=list)
    tradeoffs: list[str] = Field(default_factory=list)
    policy_note: str


class OptionAdvice(BaseModel):
    recommended_offer_id: str
    reason_codes: list[str]
    summary: str
    option_explanations: list[OptionExplanation]
    uncertainties: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def recommendation_is_explained(self):
        if self.recommended_offer_id not in {item.offer_id for item in self.option_explanations}:
            raise ValueError("recommended_offer_id is not present in option_explanations")
        return self


class AgentResult(BaseModel):
    task: Literal["IMPACT_ANALYSIS", "OPTION_ADVICE"]
    provider: str
    model: str
    used_fallback: bool
    latency_ms: int
    output: dict
    error: str = ""


class RecoveryAgents(Protocol):
    name: str

    def analyze_impact(self, context: dict) -> AgentResult: ...

    def advise_options(self, context: dict) -> AgentResult: ...


class TemplateAgents:
    """Deterministic agents used locally and whenever a model call fails."""

    name = "template"

    def analyze_impact(self, context: dict) -> AgentResult:
        started = time.perf_counter()
        disruption = context["disruption"]
        flights = context.get("affected_flights", [])
        hotels = context.get("affected_hotels", [])
        items = [
            AffectedItem(
                type="FLIGHT",
                reference_id=flight["id"],
                impact=f"{flight['label']} ({flight['route']}) may need to be replaced.",
                severity="CRITICAL" if index == 0 else "WARNING",
                evidence_ids=[f"flight:{flight['id']}"],
            )
            for index, flight in enumerate(flights)
        ]
        items.extend(
            AffectedItem(
                type="HOTEL",
                reference_id=hotel["id"],
                impact=f"{hotel['name']} may need a revised arrival time.",
                severity="WARNING",
                evidence_ids=[f"hotel:{hotel['id']}"],
            )
            for hotel in hotels
        )
        output = ImpactAnalysis(
            summary=disruption["baseline_explanation"],
            affected_items=items,
            passenger_actions=["Review the recovery options before a booking is confirmed."],
            uncertainties=[],
        )
        return AgentResult(
            task="IMPACT_ANALYSIS",
            provider=self.name,
            model="deterministic-v1",
            used_fallback=False,
            latency_ms=int((time.perf_counter() - started) * 1000),
            output=output.model_dump(),
        )

    def advise_options(self, context: dict) -> AgentResult:
        started = time.perf_counter()
        options = context["options"]
        recommended = min(options, key=lambda item: (item["rank"], item["score"], item["offer_id"]))
        explanations = []
        for item in options:
            advantages = [
                f"Ranked #{item['rank']} by the configured cost, arrival, stops, airline and risk weights.",
                f"Arrives {item['arrival_delay_minutes']} minutes after the original itinerary.",
            ]
            tradeoffs = [
                f"Costs {item['currency']} {item['price']:,.0f}.",
                f"Has {item['stops']} stop(s).",
            ]
            explanations.append(
                OptionExplanation(
                    offer_id=item["offer_id"],
                    advantages=advantages,
                    tradeoffs=tradeoffs,
                    policy_note="Passes all hard travel-policy rules.",
                )
            )
        output = OptionAdvice(
            recommended_offer_id=recommended["offer_id"],
            reason_codes=["BEST_DETERMINISTIC_SCORE", "PASSES_HARD_POLICY"],
            summary=(
                f"{recommended['label']} is the balanced recommendation based on the configured "
                "policy weights. The final booking remains subject to live revalidation."
            ),
            option_explanations=explanations,
        )
        return AgentResult(
            task="OPTION_ADVICE",
            provider=self.name,
            model="deterministic-v1",
            used_fallback=False,
            latency_ms=int((time.perf_counter() - started) * 1000),
            output=output.model_dump(),
        )


class AnthropicAgents:
    name = "anthropic"
    SYSTEM = (
        "You are a travel disruption analysis service. Return JSON only. Use only supplied facts. "
        "Never invent an offer, time, price, policy result or booking. You advise but never book."
    )

    def __init__(self) -> None:
        self.fallback = TemplateAgents()

    def _call(self, prompt: str, schema: type[BaseModel]) -> tuple[BaseModel | None, str, int]:
        started = time.perf_counter()
        if not settings.anthropic_api_key:
            return None, "ANTHROPIC_API_KEY is not configured", 0
        import httpx

        try:
            response = httpx.post(
                f"{settings.anthropic_base_url.rstrip('/')}/v1/messages",
                headers={
                    "x-api-key": settings.anthropic_api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": settings.anthropic_model,
                    "max_tokens": 1400,
                    "system": self.SYSTEM,
                    "messages": [{"role": "user", "content": prompt}],
                },
                timeout=settings.ai_timeout_seconds,
            )
            response.raise_for_status()
            text = "\n".join(
                block.get("text", "")
                for block in response.json().get("content", [])
                if block.get("type") == "text"
            ).strip()
            if text.startswith("```"):
                text = text.strip("`").removeprefix("json").strip()
            return schema.model_validate(json.loads(text)), "", int((time.perf_counter() - started) * 1000)
        except (httpx.HTTPError, json.JSONDecodeError, ValidationError, ValueError) as exc:
            log.warning("Structured agent failed; using deterministic fallback: %s", exc)
            return None, str(exc), int((time.perf_counter() - started) * 1000)

    def analyze_impact(self, context: dict) -> AgentResult:
        prompt = (
            f"Produce an impact analysis matching this JSON schema:\n"
            f"{json.dumps(ImpactAnalysis.model_json_schema())}\nContext:\n{json.dumps(context, default=str)}"
        )
        output, error, latency = self._call(prompt, ImpactAnalysis)
        if output is None:
            fallback = self.fallback.analyze_impact(context)
            return fallback.model_copy(
                update={"provider": self.name, "model": settings.anthropic_model,
                        "used_fallback": True, "latency_ms": latency, "error": error}
            )
        return AgentResult(task="IMPACT_ANALYSIS", provider=self.name, model=settings.anthropic_model,
                           used_fallback=False, latency_ms=latency, output=output.model_dump())

    def advise_options(self, context: dict) -> AgentResult:
        allowed = {item["offer_id"] for item in context["options"]}
        prompt = (
            f"Produce option advice matching this JSON schema:\n"
            f"{json.dumps(OptionAdvice.model_json_schema())}\nContext:\n{json.dumps(context, default=str)}"
        )
        output, error, latency = self._call(prompt, OptionAdvice)
        if output is not None and output.recommended_offer_id not in allowed:
            error = "Agent recommended an offer outside the candidate set"
            output = None
        if output is None:
            fallback = self.fallback.advise_options(context)
            return fallback.model_copy(
                update={"provider": self.name, "model": settings.anthropic_model,
                        "used_fallback": True, "latency_ms": latency, "error": error}
            )
        return AgentResult(task="OPTION_ADVICE", provider=self.name, model=settings.anthropic_model,
                           used_fallback=False, latency_ms=latency, output=output.model_dump())


class GeminiAgents:
    """Gemini-backed structured agents with the same deterministic fallback."""

    name = "gemini"
    SYSTEM = (
        "You are a travel disruption analysis service. Use only supplied facts. "
        "Never invent an offer, time, price, policy result or booking. You advise but never book."
    )

    def __init__(self) -> None:
        self.fallback = TemplateAgents()

    def _call(self, prompt: str, schema: type[BaseModel]) -> tuple[BaseModel | None, str, int]:
        started = time.perf_counter()
        if not settings.gemini_api_key:
            return None, "GEMINI_API_KEY is not configured", 0
        import httpx

        try:
            response = httpx.post(
                (
                    f"{settings.gemini_base_url.rstrip('/')}/v1beta/models/"
                    f"{settings.gemini_model}:generateContent"
                ),
                headers={
                    "x-goog-api-key": settings.gemini_api_key,
                    "content-type": "application/json",
                },
                json={
                    "systemInstruction": {"parts": [{"text": self.SYSTEM}]},
                    "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                    "generationConfig": {
                        "temperature": 0.1,
                        "responseFormat": {
                            "text": {
                                # REST currently exposes this field as a proto
                                # enum even though the guide displays the MIME
                                # string used by the SDK.
                                "mimeType": "APPLICATION_JSON",
                                "schema": schema.model_json_schema(),
                            }
                        },
                    },
                },
                timeout=settings.ai_timeout_seconds,
            )
            response.raise_for_status()
            candidates = response.json().get("candidates", [])
            parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
            text = "".join(part.get("text", "") for part in parts).strip()
            if not text:
                raise ValueError("Gemini returned no structured content")
            output = schema.model_validate(json.loads(text))
            return output, "", int((time.perf_counter() - started) * 1000)
        except (httpx.HTTPError, json.JSONDecodeError, ValidationError, ValueError, KeyError) as exc:
            detail = str(exc)
            if isinstance(exc, httpx.HTTPStatusError):
                body = exc.response.text.strip()
                if body:
                    detail = f"{detail}: {body[:1000]}"
            log.warning("Gemini agent failed; using deterministic fallback: %s", detail)
            return None, detail, int((time.perf_counter() - started) * 1000)

    def analyze_impact(self, context: dict) -> AgentResult:
        prompt = f"Analyse the passenger impact of this disruption.\nContext:\n{json.dumps(context, default=str)}"
        output, error, latency = self._call(prompt, ImpactAnalysis)
        if output is None:
            fallback = self.fallback.analyze_impact(context)
            return fallback.model_copy(
                update={
                    "provider": self.name,
                    "model": settings.gemini_model,
                    "used_fallback": True,
                    "latency_ms": latency,
                    "error": error,
                }
            )
        return AgentResult(
            task="IMPACT_ANALYSIS",
            provider=self.name,
            model=settings.gemini_model,
            used_fallback=False,
            latency_ms=latency,
            output=output.model_dump(),
        )

    def advise_options(self, context: dict) -> AgentResult:
        allowed = {item["offer_id"] for item in context["options"]}
        prompt = (
            "Explain the supplied rebooking options and recommend exactly one supplied offer. "
            f"Do not introduce other offers.\nContext:\n{json.dumps(context, default=str)}"
        )
        output, error, latency = self._call(prompt, OptionAdvice)
        if output is not None and output.recommended_offer_id not in allowed:
            error = "Gemini recommended an offer outside the candidate set"
            output = None
        if output is None:
            fallback = self.fallback.advise_options(context)
            return fallback.model_copy(
                update={
                    "provider": self.name,
                    "model": settings.gemini_model,
                    "used_fallback": True,
                    "latency_ms": latency,
                    "error": error,
                }
            )
        return AgentResult(
            task="OPTION_ADVICE",
            provider=self.name,
            model=settings.gemini_model,
            used_fallback=False,
            latency_ms=latency,
            output=output.model_dump(),
        )


def get_recovery_agents() -> RecoveryAgents:
    if settings.ai_provider == "anthropic":
        return AnthropicAgents()
    if settings.ai_provider == "gemini":
        return GeminiAgents()
    return TemplateAgents()
