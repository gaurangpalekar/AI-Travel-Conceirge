"""Live event fan-out.

Publishers are synchronous (the orchestrator runs in a worker thread), the SSE
endpoint subscribes asynchronously. A bounded replay list per trip lets a browser
that connects late catch up without polling.
"""
from __future__ import annotations

import json
import logging
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any, AsyncIterator

import redis
import redis.asyncio as aioredis

from app.config import settings

log = logging.getLogger(__name__)

REPLAY_LIMIT = 200
CHANNEL_PREFIX = "tdc:events:"
REPLAY_PREFIX = "tdc:replay:"


def channel_for(trip_code: str) -> str:
    return f"{CHANNEL_PREFIX}{trip_code}"


class EventBus:
    def __init__(self, url: str) -> None:
        self.url = url
        self._sync: redis.Redis | None = None
        self._memory: dict[str, deque] = defaultdict(lambda: deque(maxlen=REPLAY_LIMIT))
        self._degraded = False

    # -- connection -----------------------------------------------------------
    @property
    def sync_client(self) -> redis.Redis | None:
        if self._degraded:
            return None
        if self._sync is None:
            try:
                self._sync = redis.Redis.from_url(self.url, decode_responses=True)
                self._sync.ping()
            except Exception as exc:  # pragma: no cover - exercised only without redis
                log.warning("Redis unavailable (%s); using in-memory event buffer", exc)
                self._degraded = True
                self._sync = None
        return self._sync

    # -- publish --------------------------------------------------------------
    def publish(self, trip_code: str, event_type: str, payload: dict[str, Any]) -> dict:
        event = {
            "type": event_type,
            "trip_code": trip_code,
            "ts": datetime.now(tz=timezone.utc).isoformat(),
            "payload": payload,
        }
        raw = json.dumps(event, default=str)
        client = self.sync_client
        if client is not None:
            try:
                pipe = client.pipeline()
                pipe.publish(channel_for(trip_code), raw)
                pipe.rpush(f"{REPLAY_PREFIX}{trip_code}", raw)
                pipe.ltrim(f"{REPLAY_PREFIX}{trip_code}", -REPLAY_LIMIT, -1)
                pipe.execute()
                return event
            except Exception as exc:  # pragma: no cover
                log.warning("Publish failed, degrading to memory buffer: %s", exc)
                self._degraded = True
        self._memory[trip_code].append(raw)
        return event

    # -- replay ---------------------------------------------------------------
    def replay(self, trip_code: str, limit: int = 50) -> list[dict]:
        client = self.sync_client
        if client is not None:
            try:
                items = client.lrange(f"{REPLAY_PREFIX}{trip_code}", -limit, -1)
                return [json.loads(i) for i in items]
            except Exception:  # pragma: no cover
                pass
        return [json.loads(i) for i in list(self._memory[trip_code])[-limit:]]

    def clear(self, trip_code: str) -> None:
        client = self.sync_client
        if client is not None:
            try:
                client.delete(f"{REPLAY_PREFIX}{trip_code}")
            except Exception:  # pragma: no cover
                pass
        self._memory[trip_code].clear()

    # -- subscribe ------------------------------------------------------------
    async def subscribe(self, trip_code: str) -> AsyncIterator[str]:
        """Async generator of raw JSON strings. Falls back to polling memory."""
        try:
            client = aioredis.Redis.from_url(self.url, decode_responses=True)
            pubsub = client.pubsub()
            await pubsub.subscribe(channel_for(trip_code))
            try:
                while True:
                    message = await pubsub.get_message(
                        ignore_subscribe_messages=True, timeout=15.0
                    )
                    if message and message.get("data"):
                        yield message["data"]
                    else:
                        yield ""  # heartbeat tick
            finally:
                await pubsub.unsubscribe(channel_for(trip_code))
                await pubsub.aclose()
                await client.aclose()
        except Exception as exc:  # pragma: no cover
            log.warning("SSE falling back to memory buffer: %s", exc)
            import asyncio

            seen = len(self._memory[trip_code])
            while True:
                items = list(self._memory[trip_code])
                if len(items) > seen:
                    for raw in items[seen:]:
                        yield raw
                    seen = len(items)
                else:
                    yield ""
                await asyncio.sleep(1.0)


bus = EventBus(settings.redis_url)
