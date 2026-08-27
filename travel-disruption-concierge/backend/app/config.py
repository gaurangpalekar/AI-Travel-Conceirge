"""Central configuration. Every knob is environment driven so the same image
runs in demo (mock providers) and production (real providers) mode."""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Autonomous Travel-Disruption Concierge"
    environment: str = "local"
    log_level: str = "INFO"

    # Infrastructure
    database_url: str = "postgresql+psycopg2://tdc:tdc@postgres:5432/tdc"
    redis_url: str = "redis://redis:6379/0"

    # Provider selection: mock | amadeus  /  mock | hotelbeds  /  mock | smtp | twilio
    flight_provider: str = "mock"
    hotel_provider: str = "mock"
    notification_provider: str = "mock"

    # Amadeus (only read when flight_provider=amadeus)
    amadeus_base_url: str = "https://test.api.amadeus.com"
    amadeus_client_id: str = ""
    amadeus_client_secret: str = ""

    # Notification transports (only read when notification_provider != mock)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "concierge@example.com"
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""

    # AI is used ONLY for prose (explanations + notification wording).
    ai_provider: str = "template"  # template | anthropic
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-6"
    anthropic_base_url: str = "https://api.anthropic.com"
    ai_timeout_seconds: float = 12.0

    # Deterministic engine defaults (a trip policy may override these)
    default_safety_buffer_minutes: int = 10
    default_minimum_connection_minutes: int = 60
    delay_disruption_threshold_minutes: int = 120

    # Orchestration
    max_candidates_to_attempt: int = 5
    booking_max_attempts_per_offer: int = 2
    revalidation_price_tolerance_pct: float = 10.0
    step_pause_seconds: float = 0.6  # makes the live timeline readable in the demo

    # Seed / demo
    seed_on_startup: bool = True
    demo_base_date: str = "auto"  # "auto" => tomorrow, or an ISO date "2026-07-26"

    cors_origins: str = "*"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
