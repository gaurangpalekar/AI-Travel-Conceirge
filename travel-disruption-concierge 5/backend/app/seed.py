"""Seed data.

The core demo trip is deliberately hard-coded so the numbers in the README, the
tests and the screen all agree: BOM-DEL lands at 15:10 IST instead of 14:00, the
DEL-LHR connection leaves at 15:30 IST and needs 60 minutes.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.models import (
    AgentRun,
    AuditLog,
    Booking,
    ChatMessage,
    ChatSession,
    DemoConfig,
    DisruptionEvent,
    Flight,
    FlightStatus,
    HotelBooking,
    IdempotencyKey,
    Notification,
    OfferRecord,
    Policy,
    RecoveryRun,
    RecoveryStep,
    Traveller,
    Trip,
    TripStatus,
)
from app.providers.base import HotelBookingView
from app.providers.mock_hotel import register_booking

log = logging.getLogger(__name__)

DEMO_TRIP_CODE = "TRIP-BOM-LHR-001"
SECOND_TRIP_CODE = "TRIP-BLR-SIN-002"

IST_OFFSET = timedelta(hours=5, minutes=30)
BST_OFFSET = timedelta(hours=1)
SGT_OFFSET = timedelta(hours=8)


def base_date() -> date:
    if settings.demo_base_date and settings.demo_base_date != "auto":
        return date.fromisoformat(settings.demo_base_date)
    return (datetime.now(tz=timezone.utc) + timedelta(days=1)).date()


def _utc(day: date, hour: int, minute: int, offset: timedelta) -> datetime:
    local = datetime(day.year, day.month, day.day, hour, minute, tzinfo=timezone.utc)
    return local - offset


def wipe(db: Session) -> None:
    for model in (
        ChatMessage,
        ChatSession,
        AuditLog,
        Notification,
        Booking,
        OfferRecord,
        RecoveryStep,
        AgentRun,
        RecoveryRun,
        DisruptionEvent,
        IdempotencyKey,
        HotelBooking,
        Flight,
        Policy,
        Trip,
        Traveller,
    ):
        db.query(model).delete()
    config = db.get(DemoConfig, 1)
    if config is not None:
        config.fail_revalidation_ranks = [1]
        config.fail_booking_ranks = []
        config.hotel_update_fails = False
        config.notification_fails = False
        config.force_no_alternatives = False
        config.latency_multiplier = 1.0
    db.commit()


def seed(db: Session) -> Trip:
    day = base_date()

    traveller = Traveller(
        full_name="Ananya Rao",
        email="ananya.rao@example.com",
        phone="+919820011223",
        loyalty_tier="PLATINUM",
    )
    db.add(traveller)
    db.flush()

    trip = Trip(
        code=DEMO_TRIP_CODE,
        traveller_id=traveller.id,
        origin="BOM",
        destination="LHR",
        purpose="Client workshop, London",
        status=TripStatus.ON_TRACK.value,
        record_locator="QK7RT2",
    )
    db.add(trip)
    db.flush()

    leg_one = Flight(
        trip_id=trip.id,
        sequence=1,
        carrier="AI",
        flight_number="2984",
        origin="BOM",
        destination="DEL",
        origin_terminal="T2",
        destination_terminal="T2",
        origin_tz="Asia/Kolkata",
        destination_tz="Asia/Kolkata",
        scheduled_departure=_utc(day, 11, 30, IST_OFFSET),
        scheduled_arrival=_utc(day, 14, 0, IST_OFFSET),
        estimated_departure=_utc(day, 11, 30, IST_OFFSET),
        estimated_arrival=_utc(day, 14, 0, IST_OFFSET),
        status=FlightStatus.SCHEDULED.value,
        cabin="ECONOMY",
        fare_amount=8400,
        pnr="QK7RT2",
    )
    leg_two = Flight(
        trip_id=trip.id,
        sequence=2,
        carrier="AI",
        flight_number="111",
        origin="DEL",
        destination="LHR",
        origin_terminal="T3",
        destination_terminal="T2",
        origin_tz="Asia/Kolkata",
        destination_tz="Europe/London",
        scheduled_departure=_utc(day, 15, 30, IST_OFFSET),
        scheduled_arrival=_utc(day, 20, 15, BST_OFFSET),
        estimated_departure=_utc(day, 15, 30, IST_OFFSET),
        estimated_arrival=_utc(day, 20, 15, BST_OFFSET),
        status=FlightStatus.SCHEDULED.value,
        cabin="ECONOMY",
        fare_amount=54200,
        pnr="QK7RT2",
    )
    db.add_all([leg_one, leg_two])

    hotel = HotelBooking(
        trip_id=trip.id,
        provider_ref="HTL-LON-9021",
        hotel_name="The Waterhouse, Southwark",
        city="London",
        check_in=day,
        check_out=day + timedelta(days=3),
        expected_arrival=_utc(day, 21, 45, BST_OFFSET),
        rate_amount=31500,
        currency="INR",
        status="CONFIRMED",
    )
    db.add(hotel)

    db.add(
        Policy(
            trip_id=trip.id,
            max_price=85000,
            currency="INR",
            min_cabin="ECONOMY",
            preferred_airlines=["AI", "BA", "VS"],
            blocked_airlines=[],
            max_stops=1,
            max_arrival_delay_minutes=720,
            allow_airport_change=False,
            allow_overnight_layover=False,
            min_layover_minutes=60,
            minimum_connection_minutes=60,
            safety_buffer_minutes=10,
            auto_rebook_enabled=True,
            auto_rebook_max_price=75000,
            auto_hotel_update_enabled=True,
        )
    )

    third_traveller = Traveller(
        full_name="Meera Iyer",
        email="meera.iyer@example.com",
        phone="+919810045678",
        loyalty_tier="SILVER",
    )
    db.add(third_traveller)
    db.flush()
    third_trip = Trip(
        code="TRIP-DEL-DXB-003",
        traveller_id=third_traveller.id,
        origin="DEL",
        destination="DXB",
        purpose="Regional strategy meeting, Dubai",
        status=TripStatus.ON_TRACK.value,
        record_locator="RX8DL3",
    )
    db.add(third_trip)
    db.flush()
    db.add(
        Flight(
            trip_id=third_trip.id,
            sequence=1,
            carrier="EK",
            flight_number="511",
            origin="DEL",
            destination="DXB",
            origin_terminal="T3",
            destination_terminal="T3",
            origin_tz="Asia/Kolkata",
            destination_tz="Asia/Dubai",
            scheduled_departure=_utc(day + timedelta(days=3), 10, 35, IST_OFFSET),
            scheduled_arrival=_utc(day + timedelta(days=3), 13, 0, timedelta(hours=4)),
            estimated_departure=_utc(day + timedelta(days=3), 10, 35, IST_OFFSET),
            estimated_arrival=_utc(day + timedelta(days=3), 13, 0, timedelta(hours=4)),
            status=FlightStatus.SCHEDULED.value,
            cabin="ECONOMY",
            fare_amount=31800,
            pnr="RX8DL3",
        )
    )
    db.add(
        HotelBooking(
            trip_id=third_trip.id,
            provider_ref="HTL-DXB-3307",
            hotel_name="Downtown Business Hotel",
            city="Dubai",
            check_in=day + timedelta(days=3),
            check_out=day + timedelta(days=5),
            expected_arrival=_utc(day + timedelta(days=3), 14, 30, timedelta(hours=4)),
            rate_amount=26500,
            currency="INR",
            status="CONFIRMED",
        )
    )
    db.add(
        Policy(
            trip_id=third_trip.id,
            preferred_airlines=["EK", "AI"],
            max_price=70000,
            auto_rebook_max_price=60000,
            require_traveller_consent=True,
        )
    )

    # A second, healthy trip so the dashboard has something to compare against.
    other_traveller = Traveller(
        full_name="Vikram Shetty",
        email="vikram.shetty@example.com",
        phone="+919845567788",
        loyalty_tier="GOLD",
    )
    db.add(other_traveller)
    db.flush()

    other_trip = Trip(
        code=SECOND_TRIP_CODE,
        traveller_id=other_traveller.id,
        origin="BLR",
        destination="SIN",
        purpose="Supplier audit, Singapore",
        status=TripStatus.ON_TRACK.value,
        record_locator="MN4PQ8",
    )
    db.add(other_trip)
    db.flush()

    db.add(
        Flight(
            trip_id=other_trip.id,
            sequence=1,
            carrier="SQ",
            flight_number="509",
            origin="BLR",
            destination="SIN",
            origin_terminal="T2",
            destination_terminal="T3",
            origin_tz="Asia/Kolkata",
            destination_tz="Asia/Singapore",
            scheduled_departure=_utc(day + timedelta(days=1), 23, 40, IST_OFFSET),
            scheduled_arrival=_utc(day + timedelta(days=2), 7, 5, SGT_OFFSET),
            estimated_departure=_utc(day + timedelta(days=1), 23, 40, IST_OFFSET),
            estimated_arrival=_utc(day + timedelta(days=2), 7, 5, SGT_OFFSET),
            status=FlightStatus.SCHEDULED.value,
            cabin="ECONOMY",
            fare_amount=27400,
            pnr="MN4PQ8",
        )
    )
    db.add(
        HotelBooking(
            trip_id=other_trip.id,
            provider_ref="HTL-SIN-4410",
            hotel_name="Clarke Quay Riverside",
            city="Singapore",
            check_in=day + timedelta(days=2),
            check_out=day + timedelta(days=4),
            expected_arrival=_utc(day + timedelta(days=2), 8, 30, SGT_OFFSET),
            rate_amount=22800,
            status="CONFIRMED",
        )
    )
    db.add(
        Policy(
            trip_id=other_trip.id,
            preferred_airlines=["SQ", "AI"],
            max_price=60000,
            auto_rebook_max_price=55000,
        )
    )

    if db.get(DemoConfig, 1) is None:
        db.add(DemoConfig(id=1, fail_revalidation_ranks=[1]))

    db.commit()

    for booking in db.query(HotelBooking).all():
        register_booking(
            HotelBookingView(
                provider_ref=booking.provider_ref,
                hotel_name=booking.hotel_name,
                city=booking.city,
                check_in=booking.check_in,
                check_out=booking.check_out,
                expected_arrival=booking.expected_arrival,
                status=booking.status,
            )
        )
    return trip


def reseed(db: Session) -> Trip:
    wipe(db)
    return seed(db)


def seed_if_empty() -> None:
    db = SessionLocal()
    try:
        if db.query(Trip).count() == 0:
            seed(db)
            log.info("Seeded demo data (%s)", DEMO_TRIP_CODE)
        else:
            for booking in db.query(HotelBooking).all():
                register_booking(
                    HotelBookingView(
                        provider_ref=booking.provider_ref,
                        hotel_name=booking.hotel_name,
                        city=booking.city,
                        check_in=booking.check_in,
                        check_out=booking.check_out,
                        expected_arrival=booking.expected_arrival,
                        status=booking.status,
                    )
                )
            log.info("Existing data found; skipping seed")
    finally:
        db.close()


if __name__ == "__main__":  # pragma: no cover
    import sys

    logging.basicConfig(level=settings.log_level)
    if "--reset" in sys.argv:
        db = SessionLocal()
        try:
            reseed(db)
            log.info("Demo data reset (%s)", DEMO_TRIP_CODE)
        finally:
            db.close()
    else:
        seed_if_empty()
