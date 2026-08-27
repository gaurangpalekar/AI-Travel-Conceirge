# API reference

Base URL `http://localhost:8000`. Everything is JSON. Interactive docs generated from the code are
at `/docs`; this page is the narrative version.

Times are ISO-8601 with an offset. Money is minor-unit-free integers in the currency named
alongside it (INR throughout the demo data).

---

## Health

### `GET /api/health`

```json
{
  "status": "ok",
  "time": "2026-07-26T09:14:03.201Z",
  "providers": { "flight": "mock", "hotel": "mock", "notification": "mock", "writer": "template" },
  "database": "ok",
  "bus": "redis"
}
```

`bus` reports `memory` when Redis is unreachable; the application keeps working, single-instance.

---

## Trips

### `GET /api/trips`

Every monitored trip with its flights, hotels, open disruption count and latest recovery run.

### `GET /api/trips/{code}`

One trip in full: traveller, flights, hotels, policy, **connections** (the arithmetic below),
disruptions, runs, and `latest_run`.

```json
{
  "code": "TRIP-BOM-LHR-001",
  "status": "DISRUPTED",
  "flights": [ { "label": "AI2984", "status": "DELAYED", "delay_minutes": 70, "...": "..." } ],
  "connections": [
    {
      "inbound": "AI2984",
      "outbound": "AI111",
      "airport": "DEL",
      "available_minutes": 20,
      "minimum_connection_minutes": 60,
      "terminal_transfer_minutes": 15,
      "safety_buffer_minutes": 10,
      "required_minutes": 85,
      "slack_minutes": -65,
      "feasible": false,
      "risk": "MISSED",
      "airport_change": false
    }
  ]
}
```

### `PUT /api/trips/{code}/traveller`

Contact details, edited from the traveller's profile panel. Name, email and phone only — loyalty
tier is issued by the airline. Validates that a name is present and an email looks like one, audits
the field names that changed, and publishes `trip.updated`.

```json
{ "full_name": "Ananya Rao", "email": "ananya.rao@example.com", "phone": "+91-98200-11223" }
```

### `GET /api/trips/{code}/connections`

Just the connection assessments.

### `GET /api/trips/{code}/detections`

Runs the detector without recording anything — useful for confirming what the engine currently
believes, and for tests.

---

## Events

### `POST /api/events/flight-status`

The only way status enters the system. A feed, an airline webhook or the demo controls all use it.

```json
{
  "trip_code": "TRIP-BOM-LHR-001",
  "flight_number": "AI2984",
  "status": "DELAYED",
  "estimated_departure": "2026-07-27T12:40:00+05:30",
  "estimated_arrival": "2026-07-27T15:10:00+05:30",
  "source": "airline-feed"
}
```

Response:

```json
{
  "accepted": true,
  "duplicate": false,
  "disruption": { "type": "MISSED_CONNECTION", "headline": "...", "event_key": "..." },
  "run": { "id": "…", "state": "DETECTED" }
}
```

**Idempotency.** The same payload delivered twice returns `"duplicate": true`, changes no state and
starts no second recovery. Two levels protect this: a hash of the delivery itself, and an
`event_key` derived from the flight and its current estimated arrival — so a *new* estimate is
correctly treated as new information, while a repeat of the same one is not.

Recovery is started in the background; poll the run or subscribe to the stream to watch it.

---

## Recovery

### `GET /api/recovery/runs?trip_id=…`

### `GET /api/recovery/runs/{run_id}`

The run with its steps, offer records, bookings and notifications.

```json
{
  "id": "…",
  "state": "COMPLETED",
  "offers_seen": 19,
  "offers_valid": 11,
  "attempts": 2,
  "selected_offer_id": "TDC-BA0142",
  "hotel_updated": true,
  "notified": true,
  "explanation": "…",
  "steps": [ { "sequence": 1, "key": "impact", "title": "Assessing impact", "status": "OK" } ]
}
```

States: `DETECTED → SEARCHING → FILTERING → RANKING → REVALIDATING → BOOKING → BOOKED →
UPDATING_HOTEL → NOTIFYING → COMPLETED`, with branches to `AWAITING_APPROVAL`, `PARTIAL_SUCCESS`,
`FAILED_NO_OPTIONS` and `FAILED`. Illegal transitions raise rather than silently corrupting a run.

### `GET /api/recovery/runs/{run_id}/offers?top=3`

Ranked candidates, each with its score breakdown, and every rejected candidate with the policy
codes that dropped it.

```json
{
  "counts": { "searched": 19, "valid": 11, "rejected": 8 },
  "top": [ { "rank": 1, "offer_id": "TDC-AI0161", "score": 0.198, "breakdown": { "cost": 0.19, "arrival": 0.62, "…": 0 } } ],
  "rejected": [ { "offer_id": "TDC-IX1183", "rejections": [ { "code": "AIRPORT_CHANGE_NOT_ALLOWED", "message": "…" } ] } ]
}
```

Rejection codes: `WRONG_DESTINATION`, `AIRPORT_CHANGE_NOT_ALLOWED`, `NOT_REACHABLE`, `OVER_BUDGET`,
`CABIN_TOO_LOW`, `AIRLINE_BLOCKED`, `TOO_MANY_STOPS`, `ARRIVES_TOO_LATE`, `NO_SEATS`,
`OVERNIGHT_LAYOVER`, `LAYOVER_TOO_TIGHT`.

### `POST /api/recovery/runs/{run_id}/start`

Traveller consent. When a trip's policy sets `require_traveller_consent`, detection records the
disruption and creates the run in `DETECTED` but searches nothing and spends nothing. This endpoint
releases it. Returns `409` if the run has already moved on.

```json
{ "run_id": "…", "started": true }
```

### `POST /api/recovery/runs/{run_id}/approve`

Releases a run parked in `AWAITING_APPROVAL` because the fare exceeded the auto-rebooking ceiling.

```json
{ "approved_by": "ops-desk", "note": "traveller agreed by phone" }
```

### `POST /api/recovery/runs/{run_id}/retry-hotel`

Retries the hotel update on a `PARTIAL_SUCCESS` run. On success the run finishes `COMPLETED` and
the outstanding manual action is marked resolved.

---

## Policy

### `GET /api/policy/{trip_code}` · `PUT /api/policy/{trip_code}`

Backs the traveller's *My rules* screen at `/trip/:code/rules`.

Partial updates are fine. Ranking weights are normalised to sum to 1.0 on save; cabins are
validated; airline codes are upper-cased. Every change is written to the audit log.

```json
{
  "max_price": 85000,
  "auto_rebook_max_price": 75000,
  "min_cabin": "ECONOMY",
  "preferred_airlines": ["AI", "BA", "VS"],
  "blocked_airlines": [],
  "max_stops": 1,
  "max_arrival_delay_minutes": 600,
  "allow_airport_change": false,
  "allow_overnight_layover": false,
  "min_layover_minutes": 60,
  "minimum_connection_minutes": 60,
  "safety_buffer_minutes": 10,
  "weight_cost": 0.35,
  "weight_arrival": 0.3,
  "weight_stops": 0.15,
  "weight_airline": 0.1,
  "weight_risk": 0.1
}
```

---

## Live stream

### `GET /api/stream/{trip_code}?replay=25`

Server-sent events. The last `replay` events are delivered first so a late subscriber sees the
whole run, then live events follow, with a comment heartbeat every 15 seconds.

```
event: step.finished
data: {"type":"step.finished","trip_code":"TRIP-BOM-LHR-001","ts":"…","payload":{ … }}
```

Event types: `stream.ready`, `disruption.detected`, `disruption.duplicate`, `event.duplicate`,
`run.created`, `consent.required`, `run.state`, `step.started`, `step.finished`, `offers.ranked`, `candidate.rejected`,
`approval.required`, `hotel.failed`, `notification.sent`, `run.finished`, `flight.updated`,
`trip.updated`, `policy.updated`, `demo.reset`.

---

## Operations

### `GET /api/metrics`

Provider configuration, trip and disruption counts, run success rate, mean and p95 recovery
duration, offers evaluated versus rejected with a breakdown by reason, booking confirmations and
retries, notifications, and the audit entry count.

### `GET /api/metrics/business?days=14`

The commercial view rather than the operational one: travellers and trips covered, automation rate
(recoveries finished with no human involvement), agent hours saved against a stated manual baseline,
rebooking spend and average fare, a zero-filled daily series of disruptions against recoveries, and
the policy rejection breakdown.

The manual baseline is `MANUAL_HANDLING_MINUTES` in `app/api/ops.py` — 42 minutes, stated rather
than inferred. Change it to your desk's real figure and every derived total moves with it.

### `GET /api/audit?trip_id=&run_id=&action=&limit=200`

The append-only decision log. Every entry carries a correlation id, so one recovery can be pulled
out in full.

### `GET /api/notifications?trip_id=`

Everything sent to travellers, including bodies.

---

## Demo

### `GET /api/demo/scenarios`

The seven scenarios plus the current failure-injection configuration.

| Key                  | What it proves                                                        |
| -------------------- | --------------------------------------------------------------------- |
| `missed-connection`  | The core case: detect, rebook, move the hotel, notify                 |
| `major-delay`        | A delay past the 120-minute threshold is a disruption in its own right |
| `cancellation`       | An outright cancellation of the long-haul leg                         |
| `no-alternatives`    | Nothing bookable exists — escalate to a human                          |
| `hotel-failure`      | Flight confirmed, hotel refuses: partial success and a retry           |
| `booking-failure`    | Ranks 1 and 2 fail; the engine falls through to rank 3                 |
| `duplicate-event`    | The same event twice produces exactly one recovery                     |

### `POST /api/demo/scenario/{key}`

```json
{ "trip_code": "TRIP-BOM-LHR-001", "replay_duplicate": false }
```

### `GET /api/demo/config` · `PUT /api/demo/config`

Failure injection: `fail_revalidation_ranks`, `fail_booking_ranks`, `hotel_update_fails`,
`notification_fails`, `force_no_alternatives`, `latency_multiplier`. All fixed values — nothing in
the demo is random.

### `POST /api/demo/reset`

Wipes and reseeds the demo data.

### `GET /api/demo/outbox`

The mock notification provider's outbox.
