from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.bus import bus

router = APIRouter(prefix="/api", tags=["stream"])

SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


@router.get("/stream/{trip_code}")
async def stream(trip_code: str, request: Request, replay: int = 25) -> StreamingResponse:
    """Live recovery feed for one trip.

    Sends the last `replay` events first so a browser that joins mid-recovery
    still renders the full timeline, then streams new events as they happen.
    """

    async def generator():
        yield "retry: 3000\n\n"
        for event in bus.replay(trip_code, limit=max(0, min(replay, 200))):
            event = {**event, "replayed": True}
            yield f"event: {event['type']}\ndata: {json.dumps(event, default=str)}\n\n"
        yield f"event: stream.ready\ndata: {json.dumps({'trip_code': trip_code})}\n\n"

        async for raw in bus.subscribe(trip_code):
            if await request.is_disconnected():
                break
            if not raw:
                yield ": heartbeat\n\n"
                continue
            try:
                event = json.loads(raw)
            except json.JSONDecodeError:
                continue
            yield f"event: {event.get('type', 'message')}\ndata: {raw}\n\n"
            await asyncio.sleep(0)

    return StreamingResponse(generator(), media_type="text/event-stream", headers=SSE_HEADERS)
