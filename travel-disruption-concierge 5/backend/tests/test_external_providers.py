from datetime import datetime, timezone

from app.models import ExternalApiCall, ExternalDataSnapshot
from app.providers.aviationstack_status import LiveFlightStatus
from app.providers.rapidapi_travel import RapidApiTravelProvider


def test_provider_state_preserves_mock_fallback(client, trip):
    body = client.get("/api/external/providers").json()
    assert body["fallback"]["database_preserved"] is True
    assert body["fallback"]["flight_search"] == "mock"
    assert body["fallback"]["hotel_search"] == "mock"


def test_manual_live_status_refresh_uses_existing_detection_pipeline(
    client, trip, db, monkeypatch
):
    def fake_fetch(self, flight_number, flight_date):
        flight = trip.flights[0]
        return LiveFlightStatus(
            external_id="live-1",
            flight_number=flight_number,
            status="CANCELLED",
            estimated_departure=flight.scheduled_departure,
            estimated_arrival=flight.scheduled_arrival,
            departure_terminal="2",
            departure_gate="A1",
            arrival_terminal="3",
            arrival_gate="B2",
            delay_minutes=0,
            raw={"flight_status": "cancelled"},
            latency_ms=25,
        )

    monkeypatch.setattr(
        "app.api.external.AviationstackStatusProvider.fetch", fake_fetch
    )
    response = client.post(f"/api/external/trips/{trip.code}/refresh-status")
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "aviationstack"
    assert body["status"]["status"] == "CANCELLED"
    assert body["outcome"]["awaiting_user_action"] is True
    assert db.query(ExternalApiCall).filter_by(provider="aviationstack").count() == 1
    assert db.query(ExternalDataSnapshot).filter_by(kind="flight_status").count() == 1


def test_external_searches_are_normalized_and_snapshotted(client, trip, db, monkeypatch):
    def fake_flights(self, *args):
        return (
            [{"external_id": "flight-1", "price": 500, "currency": "INR", "source": "rapidapi-sky-scrapper"}],
            {"latency_ms": 10, "raw": {"data": {"itineraries": []}}},
        )

    def fake_hotels(self, *args):
        return (
            [{"external_id": "hotel-1", "name": "Test Hotel", "price": 1000, "currency": "INR"}],
            {"latency_ms": 11, "raw": {"data": {"hotels": []}}},
        )

    monkeypatch.setattr("app.api.external.RapidApiTravelProvider.search_flights", fake_flights)
    monkeypatch.setattr("app.api.external.RapidApiTravelProvider.search_hotels", fake_hotels)
    # Construction normally validates the secret; bypass it for contract tests.
    monkeypatch.setattr("app.api.external.RapidApiTravelProvider.__init__", lambda self: None)

    flights = client.post(
        "/api/external/search/flights",
        json={
            "origin": "Delhi",
            "destination": "London",
            "departure_date": "2026-08-10",
            "adults": 1,
            "currency": "INR",
        },
    )
    hotels = client.post(
        "/api/external/search/hotels",
        json={
            "destination_id": "-2092174",
            "check_in": "2026-08-10",
            "check_out": "2026-08-12",
            "adults": 1,
            "rooms": 1,
            "currency": "INR",
        },
    )
    assert flights.status_code == 200
    assert hotels.status_code == 200
    assert flights.json()["offers"][0]["external_id"] == "flight-1"
    assert hotels.json()["offers"][0]["external_id"] == "hotel-1"
    assert db.query(ExternalDataSnapshot).count() == 2


def test_sky_scrapper_nested_airport_identifiers_are_normalized(monkeypatch):
    monkeypatch.setattr("app.providers.rapidapi_travel.settings.rapidapi_key", "test-key")
    provider = RapidApiTravelProvider()
    monkeypatch.setattr(
        provider,
        "_get",
        lambda *args: (
            {
                "data": [
                    {
                        "navigation": {
                            "entityId": "95673498",
                            "relevantFlightParams": {
                                "skyId": "DEL",
                                "entityId": "95673498",
                            },
                        }
                    }
                ]
            },
            12,
        ),
    )
    airport, latency = provider.resolve_airport("Delhi")
    assert airport == {"skyId": "DEL", "entityId": "95673498"}
    assert latency == 12
