from app.config import settings
from app.models import Booking, ChatMessage, ChatSession, Notification, Trip


def test_chat_session_answers_from_verified_trip_data(client, trip, monkeypatch):
    monkeypatch.setattr(settings, "ai_provider", "template")
    created = client.post("/api/chat/sessions", json={"trip_code": trip.code})
    assert created.status_code == 200
    session_id = created.json()["id"]

    response = client.post(
        f"/api/chat/sessions/{session_id}/messages",
        json={"message": "What is my current itinerary?"},
    )
    assert response.status_code == 200
    assistant = response.json()["assistant_message"]
    assert assistant["role"] == "assistant"
    assert assistant["tool_name"] == "get_current_itinerary"
    assert assistant["used_fallback"] is True
    assert "AI2984" in assistant["content"]
    assert assistant["sources"][0]["type"] == "trip"


def test_chat_is_read_only_and_persists_conversation(client, trip, db, monkeypatch):
    monkeypatch.setattr(settings, "ai_provider", "template")
    session_id = client.post(
        "/api/chat/sessions", json={"trip_code": trip.code}
    ).json()["id"]
    client.post(
        f"/api/chat/sessions/{session_id}/messages",
        json={"message": "What is my booking status?"},
    )

    detail = client.get(f"/api/chat/sessions/{session_id}")
    assert detail.status_code == 200
    assert [message["role"] for message in detail.json()["messages"]] == ["user", "assistant"]
    assert db.query(ChatSession).count() == 1
    assert db.query(ChatMessage).count() == 2
    assert detail.json()["messages"][1]["tool_name"] == "get_booking_status"


def test_chat_rejects_unknown_trip(client):
    response = client.post("/api/chat/sessions", json={"trip_code": "DOES-NOT-EXIST"})
    assert response.status_code == 404


def test_demo_reset_removes_chat_records(client, trip, db, monkeypatch):
    monkeypatch.setattr(settings, "ai_provider", "template")
    session_id = client.post(
        "/api/chat/sessions", json={"trip_code": trip.code}
    ).json()["id"]
    client.post(
        f"/api/chat/sessions/{session_id}/messages",
        json={"message": "What is my hotel status?"},
    )

    response = client.post("/api/demo/reset")
    assert response.status_code == 200
    assert db.query(ChatSession).count() == 0
    assert db.query(ChatMessage).count() == 0


def test_chat_can_search_select_and_confirm_a_new_flight(client, trip, db, monkeypatch):
    monkeypatch.setattr(settings, "ai_provider", "template")
    session_id = client.post(
        "/api/chat/sessions", json={"trip_code": trip.code}
    ).json()["id"]

    searched = client.post(
        f"/api/chat/sessions/{session_id}/messages",
        json={"message": "Book me a direct flight from Delhi to London tomorrow"},
    )
    assert searched.status_code == 200
    booking = searched.json()["assistant_message"]["tool_result"]["booking"]
    assert booking["state"] == "OPTIONS_PRESENTED"
    assert len(booking["options"]) == 3
    assert booking["options"][0]["recommended"] is True
    chosen = booking["options"][1]["offer"]["offer_id"]

    selected = client.post(
        f"/api/chat/sessions/{session_id}/booking/select",
        json={"offer_id": chosen},
    )
    assert selected.status_code == 200
    assert selected.json()["assistant_message"]["tool_result"]["booking"]["state"] == "AWAITING_CONFIRMATION"

    confirmed = client.post(f"/api/chat/sessions/{session_id}/booking/confirm")
    assert confirmed.status_code == 200
    result = confirmed.json()["assistant_message"]["tool_result"]["booking"]
    assert result["state"] == "CONFIRMED"
    assert result["result"]["offer_id"] == chosen
    assert result["result"]["provider_ref"].startswith("MOCKBK-")
    assert result["result"]["trip_code"].startswith("BOOK-")
    assert db.query(Booking).filter(Booking.run_id == session_id).count() == 1
    assert db.query(Notification).filter(Notification.generated_by == "chat-booking").count() == 1
    saved_trip = db.query(Trip).filter(Trip.code == result["result"]["trip_code"]).one()
    assert saved_trip.status == "ON_TRACK"
    assert len(saved_trip.flights) >= 1
    assert saved_trip.record_locator == result["result"]["provider_ref"][:12]


def test_chat_booking_requires_a_displayed_option(client, trip):
    session_id = client.post(
        "/api/chat/sessions", json={"trip_code": trip.code}
    ).json()["id"]
    response = client.post(
        f"/api/chat/sessions/{session_id}/booking/select",
        json={"offer_id": "INVENTED-OFFER"},
    )
    assert response.status_code == 422


def test_booking_launcher_prompt_is_persisted_in_chat_memory(client, trip):
    session_id = client.post(
        "/api/chat/sessions", json={"trip_code": trip.code}
    ).json()["id"]
    started = client.post(f"/api/chat/sessions/{session_id}/booking/start")
    assert started.status_code == 200
    message = started.json()["assistant_message"]
    assert "Tell me what you would like to book" in message["content"]
    assert message["tool_result"]["booking"]["state"] == "COLLECTING_DETAILS"

    restored = client.get(f"/api/chat/sessions/{session_id}").json()
    assert restored["booking"]["state"] == "COLLECTING_DETAILS"
    assert [item["content"] for item in restored["messages"]] == [message["content"]]
