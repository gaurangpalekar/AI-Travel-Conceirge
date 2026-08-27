import httpx

from app.ai.agents import GeminiAgents, ImpactAnalysis, OptionAdvice, TemplateAgents
from app.config import settings


def test_template_impact_agent_returns_schema_valid_output():
    result = TemplateAgents().analyze_impact(
        {
            "disruption": {"baseline_explanation": "The connection will be missed."},
            "affected_flights": [
                {"id": "f1", "label": "AI101", "route": "DEL-LHR", "status": "SCHEDULED"}
            ],
            "affected_hotels": [
                {"id": "h1", "name": "Example Hotel", "ref": "H1", "city": "London"}
            ],
        }
    )
    output = ImpactAnalysis.model_validate(result.output)
    assert output.affected_items[0].evidence_ids == ["flight:f1"]
    assert output.summary == "The connection will be missed."


def test_template_option_agent_recommends_only_a_supplied_offer():
    result = TemplateAgents().advise_options(
        {
            "options": [
                {
                    "offer_id": "o2",
                    "label": "Option 2",
                    "rank": 2,
                    "score": 0.3,
                    "price": 200,
                    "currency": "INR",
                    "stops": 1,
                    "arrival_delay_minutes": 90,
                },
                {
                    "offer_id": "o1",
                    "label": "Option 1",
                    "rank": 1,
                    "score": 0.2,
                    "price": 250,
                    "currency": "INR",
                    "stops": 0,
                    "arrival_delay_minutes": 30,
                },
            ]
        }
    )
    output = OptionAdvice.model_validate(result.output)
    assert output.recommended_offer_id == "o1"
    assert {item.offer_id for item in output.option_explanations} == {"o1", "o2"}


def test_gemini_agent_falls_back_when_api_key_is_missing(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    result = GeminiAgents().analyze_impact(
        {
            "disruption": {"baseline_explanation": "The connection will be missed."},
            "affected_flights": [],
            "affected_hotels": [],
        }
    )

    assert result.provider == "gemini"
    assert result.used_fallback is True
    assert result.error == "GEMINI_API_KEY is not configured"
    assert ImpactAnalysis.model_validate(result.output).summary


def test_gemini_agent_uses_valid_structured_response(monkeypatch):
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": (
                                        '{"summary":"Connection is unreachable.",'
                                        '"affected_items":[],"passenger_actions":[],'
                                        '"uncertainties":[]}'
                                    )
                                }
                            ]
                        }
                    }
                ]
            }

    captured = {}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        return FakeResponse()

    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    monkeypatch.setattr(httpx, "post", fake_post)
    result = GeminiAgents().analyze_impact({"disruption": {}, "affected_flights": []})

    assert result.used_fallback is False
    assert result.provider == "gemini"
    assert result.output["summary"] == "Connection is unreachable."
    assert captured["kwargs"]["headers"]["x-goog-api-key"] == "test-key"
    response_format = captured["kwargs"]["json"]["generationConfig"]["responseFormat"]
    assert response_format["text"]["mimeType"] == "APPLICATION_JSON"
    assert response_format["text"]["schema"]["type"] == "object"
