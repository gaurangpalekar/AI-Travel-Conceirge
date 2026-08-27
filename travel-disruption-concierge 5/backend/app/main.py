from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import chat, demo, events, external, ops, policy, recovery, stream, trips
from app.bus import bus
from app.config import settings
from app.db import engine
from app.providers.registry import provider_summary
from app.seed import seed_if_empty

logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
)
log = logging.getLogger("tdc")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.seed_on_startup:
        try:
            seed_if_empty()
        except Exception as exc:  # pragma: no cover
            log.error("Seeding skipped: %s", exc)
    log.info("Providers: %s", provider_summary())
    yield


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description=(
        "Monitors live itineraries, detects cancellations, long delays and missed "
        "connections, then searches, filters, ranks, revalidates, rebooks, updates the "
        "hotel and notifies the traveller - deterministically, with a full audit trail."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")] if settings.cors_origins else ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(trips.router)
app.include_router(events.router)
app.include_router(recovery.router)
app.include_router(policy.router)
app.include_router(ops.router)
app.include_router(demo.router)
app.include_router(stream.router)
app.include_router(chat.router)
app.include_router(external.router)


@app.get("/api/health", tags=["ops"])
def health() -> dict:
    database = "up"
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("SELECT 1")
    except Exception as exc:  # pragma: no cover
        database = f"down: {exc}"

    redis_state = "up"
    client = bus.sync_client
    if client is None:
        redis_state = "degraded: in-memory event buffer"
    else:
        try:
            client.ping()
        except Exception as exc:  # pragma: no cover
            redis_state = f"down: {exc}"

    return {
        "status": "ok" if database == "up" else "degraded",
        "environment": settings.environment,
        "database": database,
        "redis": redis_state,
        "providers": provider_summary(),
    }
