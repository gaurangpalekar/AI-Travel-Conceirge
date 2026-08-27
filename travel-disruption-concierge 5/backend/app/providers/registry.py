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
from app.providers.rapidapi_travel import RapidApiRecoveryFlightProvider


def build_flight_provider(
    script: FailureScript | None = None, *, use_search_provider: bool = True
) -> FlightProvider:
    if (
        use_search_provider
        and settings.flight_search_provider == "rapidapi"
        and settings.rapidapi_key
    ):
        return RapidApiRecoveryFlightProvider(script=script)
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
        "flight_status": settings.flight_status_provider,
        "flight_search": settings.flight_search_provider,
        "hotel_search": settings.hotel_search_provider,
        "hotel": settings.hotel_provider,
        "notification": settings.notification_provider,
        "ai": settings.ai_provider,
    }
