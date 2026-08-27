import { useEffect, useRef, useState } from "react";

import { streamUrl } from "../lib/api";
import type { LiveEvent } from "../types";

const EVENT_NAMES = [
  "run.created",
  "consent.required",
  "run.state",
  "step.started",
  "step.finished",
  "offers.ranked",
  "candidate.rejected",
  "approval.required",
  "hotel.failed",
  "notification.sent",
  "run.finished",
  "trip.updated",
  "flight.updated",
  "disruption.detected",
  "disruption.duplicate",
  "event.duplicate",
  "policy.updated",
  "demo.reset",
  "stream.ready",
];

export type StreamStatus = "connecting" | "live" | "offline";

/**
 * Subscribes to the trip's server-sent event feed.
 * Returns every event received (replayed history first) plus a connection state.
 */
export function useEventStream(tripCode: string | undefined, onEvent?: (event: LiveEvent) => void) {
  const [events, setEvents] = useState<LiveEvent[]>([]);
  const [status, setStatus] = useState<StreamStatus>("connecting");
  const handler = useRef(onEvent);
  handler.current = onEvent;

  useEffect(() => {
    if (!tripCode) return;
    setEvents([]);
    setStatus("connecting");

    const source = new EventSource(streamUrl(tripCode));

    const push = (raw: MessageEvent) => {
      try {
        const parsed = JSON.parse(raw.data) as LiveEvent;
        setEvents((current) => [...current, parsed].slice(-400));
        handler.current?.(parsed);
      } catch {
        /* a heartbeat or malformed frame; nothing to do */
      }
    };

    source.onopen = () => setStatus("live");
    source.onerror = () => setStatus("offline");
    source.onmessage = push;
    EVENT_NAMES.forEach((name) => source.addEventListener(name, push as EventListener));
    source.addEventListener("stream.ready", () => setStatus("live"));

    return () => {
      EVENT_NAMES.forEach((name) => source.removeEventListener(name, push as EventListener));
      source.close();
    };
  }, [tripCode]);

  return { events, status };
}
