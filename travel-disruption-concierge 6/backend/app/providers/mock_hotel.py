"""Mock hotel provider.

Holds an in-memory reservation ledger seeded from the database. `update_arrival`
is idempotent on key and can be scripted to fail so the partial-failure path is
demonstrable on demand.
"""
from __future__ import annotations

from datetime import date, datetime

from app.providers.base import (
    HotelBookingView,
    HotelUpdateResult,
    ProviderError,
)

_LEDGER: dict[str, HotelBookingView] = {}
_UPDATES: dict[str, HotelUpdateResult] = {}


def register_booking(view: HotelBookingView) -> None:
    _LEDGER[view.provider_ref] = view


def reset_ledger() -> None:
    _LEDGER.clear()
    _UPDATES.clear()


class MockHotelProvider:
    name = "mock-hotel"

    def __init__(self, fail_updates: bool = False) -> None:
        self.fail_updates = fail_updates

    def get_booking(self, provider_ref: str) -> HotelBookingView:
        view = _LEDGER.get(provider_ref)
        if view is None:
            raise ProviderError(f"Unknown hotel reference {provider_ref}", code="BOOKING_NOT_FOUND")
        return view

    def update_arrival(
        self,
        provider_ref: str,
        *,
        new_check_in: date,
        new_expected_arrival: datetime,
        note: str,
        idempotency_key: str,
    ) -> HotelUpdateResult:
        if idempotency_key in _UPDATES:
            previous = _UPDATES[idempotency_key]
            return HotelUpdateResult(**{**previous.__dict__, "idempotent_replay": True})

        view = self.get_booking(provider_ref)

        if self.fail_updates:
            return HotelUpdateResult(
                provider_ref=provider_ref,
                status="FAILED",
                error="Property management system rejected the change (no late-arrival inventory).",
            )

        view.check_in = new_check_in
        view.expected_arrival = new_expected_arrival
        view.status = "MODIFIED"
        result = HotelUpdateResult(
            provider_ref=provider_ref,
            status="UPDATED",
            new_check_in=new_check_in,
            new_expected_arrival=new_expected_arrival,
            note=note,
        )
        _UPDATES[idempotency_key] = result
        return result
