# Architecture

## The shape of it

```
                    flight-status events
                            │
                            ▼
   ┌─────────────────────────────────────────────────────────┐
   │  FastAPI                                                │
   │                                                         │
   │   api/events ──► core/detection ──► core/orchestrator   │
   │                        │                    │           │
   │                  deterministic         providers/       │
   │                  engine (core/)        (flights,        │
   │                   timing               hotels,          │
   │                   policy               notifications)   │
   │                   scoring                   │           │
   │                   state                     │           │
   │                   idempotency          ai/writer        │
   │                        │                    │           │
   │                        ▼                    ▼           │
   │                   PostgreSQL           event bus ──► SSE│
   └─────────────────────────────────────────────────────────┘
                            │                     │
                       audit log            React console
```

A Mermaid version is in [`architecture.mmd`](architecture.mmd).

## The rule that shapes everything

**Code decides, the model narrates.** Timing, policy evaluation, ranking, booking status,
idempotency and state transitions are ordinary Python with unit tests. The language model is asked
for two strings: a sentence explaining the disruption and the wording of the traveller's message.
It never selects a flight, never approves a spend and cannot alter a number — its system prompt
forbids it, the numbers are injected already formatted, and if the call fails the template writer
takes over silently. With the default `AI_PROVIDER=template` there is no model call at all.

This is not squeamishness. A rebooking system that cannot be reasoned about is a system nobody
will switch on.

---

## Backend layers

### `app/core` — the engine

No I/O beyond the database session it is handed. Every module here is directly unit-tested.

- **`timing.py`** — the arithmetic. Terminal-transfer times per airport pair, the connection
  assessment, delay computation, earliest feasible replacement departure. A connection is legal
  when `available ≥ minimum connection + terminal transfer + safety buffer`; the verdict is `SAFE`,
  `TIGHT` (under 20 minutes of slack) or `MISSED`.
- **`policy.py`** — filtering. Each candidate is checked against budget, cabin, airline preferences
  and blocks, stop count, arrival delay, airport changes, overnight layovers, layover length,
  reachability and seat availability. Failures are returned as codes with human-readable messages,
  not booleans, so the console can explain itself.
- **`scoring.py`** — ranking. Cost, arrival time, stops, airline preference and connection risk are
  each normalised across the surviving candidates, multiplied by the policy's weights and summed.
  Lower wins. Ties break on price, then arrival, then offer id, so the order is stable regardless
  of the order the provider returned things in.
- **`state.py`** — the run state machine as an explicit transition map. Anything else raises
  `InvalidTransition`.
- **`idempotency.py`** — claim/remember over a database table, plus a Redis lock when available.
- **`detection.py`** — pure `detect()` over a trip, plus recording that dedupes on an event key of
  flight and current estimated arrival.
- **`orchestrator.py`** — the saga. One class, one linear method, every step persisted before it is
  published.

### `app/providers` — the outside world

Each is a `Protocol` with a mock and at least one real implementation:

| Protocol               | Mock                  | Real                                        |
| ---------------------- | --------------------- | ------------------------------------------- |
| `FlightProvider`       | 19-offer catalogue    | `AmadeusFlightProvider` (search/price/order)|
| `HotelProvider`        | in-memory ledger      | interface ready for a PMS or channel manager|
| `NotificationProvider` | outbox                | SMTP, Twilio                                |

The mock catalogue is positioned *relative* to the disrupted flight rather than at fixed clock
times, so the demo behaves identically whatever date it runs on. It is also built to exercise every
rejection code: something too expensive, something in the wrong cabin, something with an overnight
layover, something arriving at a different London airport, something unreachable in the time
available.

### `app/api` — transport only

Routers translate HTTP to engine calls and back. No business rules live here.

---

## Data model

Fourteen tables. The ones that carry the weight:

- **`disruption_events`** — unique on `event_key`. This is what stops a chatty feed from starting
  four recoveries for one delay.
- **`recovery_runs`** — unique on `idempotency_key` (derived from the disruption event), so one
  disruption can only ever have one recovery.
- **`recovery_steps`** — the timeline, persisted before it is streamed. Refresh the page mid-run and
  nothing is lost.
- **`offer_records`** — every candidate considered, its rank, its score breakdown and, if it was
  dropped, exactly why. This is what makes the ranking auditable months later.
- **`bookings`** — unique on `idempotency_key`, one row per attempt including failures.
- **`audit_logs`** — append-only, correlation-id stamped.
- **`idempotency_keys`** — generic claim table for event delivery and provider calls.
- **`demo_config`** — a single row of failure injection, so demonstrations are reproducible.

---

## Concurrency and delivery

Endpoints are synchronous and run in FastAPI's threadpool; only the SSE endpoint is async. Recovery
runs as a background task with its own session, so the HTTP response returns immediately while the
saga proceeds.

Events fan out through Redis pub/sub, with a bounded replay list of the last 200 events per trip so
a browser that connects mid-run still sees the whole story. When Redis is absent the bus falls back
to an in-process implementation — fine for one instance, which is why the test suite needs no Redis
at all.

Failure is expected, not exceptional:

| Failure                        | Response                                                        |
| ------------------------------ | --------------------------------------------------------------- |
| Duplicate event                | Suppressed at two levels; audited; no second run                |
| Price moved on revalidation    | Beyond tolerance, the candidate is dropped and the next is tried |
| Transient booking error        | Retried with the same idempotency key                           |
| Permanent booking error        | Candidate abandoned, fall through to the next rank              |
| Every candidate exhausted      | `FAILED_NO_OPTIONS`, manual actions raised, traveller told       |
| Fare above the automation cap  | `AWAITING_APPROVAL` — the run stops rather than spending         |
| Hotel update fails             | `PARTIAL_SUCCESS`; flight stands, manual action raised, retryable|
| Notification fails             | Recorded as failed; the recovery itself is not rolled back      |

---

## Frontend

React with TypeScript and Tailwind, served by nginx in production with SSE buffering explicitly
disabled. Pages fetch their own data and subscribe to the trip's event stream; any event triggers a
refetch, which keeps the client simple and the server the single source of truth.

The visual language is airline operations rather than consumer travel: the recurring element is a
**flight progress strip** — a card with a coloured status edge and monospace data, after the paper
strips controllers slide across a board. Flights, recovery steps and candidate offers are all
strips, which lets one idea carry the whole application. Numeric columns use tabular figures so
values line up and changes are easy to spot.

---

## What would change for production

- Replace the background task with a queue (Celery, RQ or Temporal) so recovery survives a restart
  and can be retried from the last completed step.
- Add a scheduler that polls the flight feed rather than waiting to be pushed to.
- Row-level locking on the run when scaling past one backend instance; the idempotency table
  already carries most of the weight.
- Real authentication, per-traveller authorisation, and PII redaction in the audit log.
- The `AWAITING_APPROVAL` path is where a payment authorisation and a real approval workflow belong.
