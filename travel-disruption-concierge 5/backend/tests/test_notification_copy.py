from app.ai.writer import (
    MAX_NOTIFICATION_BODY_WORDS,
    MAX_NOTIFICATION_SUBJECT_CHARS,
    TemplateWriter,
    _notification_is_concise,
)


def test_detected_notification_is_short_and_actionable():
    subject, body = TemplateWriter().compose_notification(
        {
            "outcome": "DETECTED",
            "traveller_name": "Ananya Rao",
            "disruption_type": "CANCELLATION",
            "flight_label": "AI111",
            "headline": "AI111 DEL-LHR cancelled",
        }
    )
    assert subject == "Flight cancelled: AI111"
    assert "not changed your booking" in body
    assert "explore rebooking options" in body
    assert _notification_is_concise(subject, body)


def test_completed_notification_keeps_essential_facts_within_limits():
    subject, body = TemplateWriter().compose_notification(
        {
            "outcome": "COMPLETED",
            "traveller_name": "Ananya Rao",
            "offer_label": "BA142 + BA281",
            "departure_local": "27 Jul 14:10 UTC",
            "arrival_local": "27 Jul 23:20 UTC",
            "booking_ref": "MOCKBK-123456",
            "hotel_line": "Your hotel has been updated for the later arrival.",
        }
    )
    assert "MOCKBK-123456" in body
    assert len(subject) <= MAX_NOTIFICATION_SUBJECT_CHARS
    assert len(body.split()) <= MAX_NOTIFICATION_BODY_WORDS
    assert _notification_is_concise(subject, body)


def test_verbose_model_copy_is_rejected():
    assert not _notification_is_concise("A" * 73, "Short body")
    assert not _notification_is_concise("Trip update", "word " * 86)
