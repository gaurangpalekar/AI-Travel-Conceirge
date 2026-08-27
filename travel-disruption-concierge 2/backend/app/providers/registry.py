from __future__ import annotations

from app.config import settings
from app.providers.amadeus_flight import AmadeusFlightProvider
from app.providers.base import FlightProvider, HotelProvider, NotificationProvider
from app.providers.mock_flight import FailureScript, MockFlightProvider
from app.providers.mock_hotel import MockHotelProvider
from app.providers.notifications import (
    MockNotificationProvider,
    SmtpNotificationProvider,
    TwilioNotificationProvider,
)


def build_flight_provider(script: FailureScript | None = None) -> FlightProvider:
    if settings.flight_provider == "amadeus":
        return AmadeusFlightProvider()
    return MockFlightProvider(script=script)


def build_hotel_provider(fail_updates: bool = False) -> HotelProvider:
    # Add real PMS/hotel adapters here; the interface is providers.base.HotelProvider.
    return MockHotelProvider(fail_updates=fail_updates)


def build_notification_provider(fail: bool = False) -> NotificationProvider:
    if settings.notification_provider == "smtp":
        return SmtpNotificationProvider()
    if settings.notification_provider == "twilio":
        return TwilioNotificationProvider()
    return MockNotificationProvider(fail=fail)


def provider_summary() -> dict:
    return {
        "flight": settings.flight_provider,
        "hotel": settings.hotel_provider,
        "notification": settings.notification_provider,
        "ai": settings.ai_provider,
    }
