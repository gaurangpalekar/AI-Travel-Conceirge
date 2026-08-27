# Autonomous Travel-Disruption Concierge

Monitors live itineraries, notices when a trip has broken, and puts it back together — searching
alternatives, filtering them against the traveller's own rules, rebooking, moving the hotel and
telling the traveller what happened, while showing every step as it occurs and keeping a complete
audit trail.

The demo case: **Mumbai → Delhi → London**. The first leg lands at 15:10 instead of 14:00. The
onward flight leaves at 15:30 and needs an hour. The connection is gone, and the system works that
out and fixes it without being asked.

```
cp .env.example .env
docker compose up --build
```

Then open **http://localhost:5173**. The default view is the traveller experience; use
**Staff view → Simulator** to run the *Missed connection* scenario. Demo scenarios now stop after
showing the disruption. Recovery search and AI analysis begin only when the traveller or staff
chooses **Explore rebooking options**, and booking waits for approval.

| Service        | URL                                    |
| -------------- | -------------------------------------- |
| Console        | http://localhost:5173                  |
| API            | http://localhost:8000/api/health       |
| OpenAPI / docs | http://localhost:8000/docs             |

Nothing needs an account, an API key or a credit card. Mock providers are the default and are
deterministic: the same scenario produces the same run every time.

### Agent-driven analysis

Every recovery now invokes two structured backend agents:

- **Impact Analysis Agent** explains which passenger bookings and downstream plans are affected.
- **Option Advisor Agent** explains the trade-offs among policy-valid alternatives and recommends
  one of the options returned and scored by the deterministic engine.

With the default `AI_PROVIDER=template`, both agents run locally with deterministic output.

To use Gemini for both agents:

```env
AI_PROVIDER=gemini
GEMINI_API_KEY=your-key
GEMINI_MODEL=gemini-3.6-flash
```

To use Claude instead, set `AI_PROVIDER=anthropic` and `ANTHROPIC_API_KEY`. Model responses are
JSON-schema validated and automatically fall back to the local template agents if the key is
missing, the request fails, or the output is invalid. Agents cannot search inventory, alter policy
results, approve spending or call the booking provider. Each invocation is stored in `agent_runs`
and returned in recovery-run API responses.

### Trip Assistant

Each traveller trip page includes a floating, right-side read-only chatbot. It can answer questions about the current
itinerary, disruption, ranked alternatives, policy, booking and hotel by loading the latest
database records before every answer. Chat sessions and messages are persisted for audit. Gemini
explains verified tool results; template responses take over if Gemini is unavailable. The chat has
no booking, cancellation, approval or policy-editing tools.

Traveller trip pages also include a live **Travel updates** notification centre. Detection creates a
short in-app alert before any AI or recovery work begins; recovery later adds the confirmed booking,
hotel or escalation notification. Notification subjects are capped at 72 characters and bodies at
85 words. Verbose model rewrites are rejected in favour of the deterministic concise template.

---

## What it actually does

**Detection.** Every flight-status event is assessed against the itinerary. Three things count as a
disruption: a cancellation, a delay over 120 minutes, and a connection that can no longer be made.
The last one is arithmetic, not a guess:

```
available   = departure of the onward flight − estimated arrival of the inbound flight
required    = minimum connection time + terminal transfer + safety buffer
slack       = available − required          → negative means the connection is missed
```

For the demo trip: `20 − (60 + 15 + 10) = −65 minutes`. Missed.

**Recovery.** Once a disruption is recorded, one saga runs to completion:

1. work out which flights and hotel bookings are affected;
2. search alternatives — the mock catalogue returns **19**;
3. filter each one against the traveller's policy, recording *why* anything was dropped;
4. rank the survivors on cost, arrival time, stops, airline preference and connection risk;
5. revalidate the top candidate's price and seats before spending money;
6. book it if it sits inside the automation limits, otherwise stop and ask a human;
7. if booking fails, fall through to the next candidate — retrying transient errors, abandoning
   permanent ones;
8. rewrite the itinerary and push the new arrival time to the hotel;
9. notify the traveller;
10. finish as `COMPLETED`, `PARTIAL_SUCCESS` or an escalation, with every step timestamped.

**Determinism.** Timing, policy checks, scoring, booking status, idempotency and state transitions
are ordinary code with unit tests. The language model analyses impact, explains ranked choices,
words notifications and answers read-only trip questions. It is never allowed to choose or book a
flight, and it cannot change a number. With `AI_PROVIDER=template`, all explanations come from
local templates.

---

## Main screens

| Screen                   | Where                                | What it shows                                                      |
| ------------------------ | ------------------------------------ | ------------------------------------------------------------------ |
| Traveller trips          | `/`                                           | Passenger-friendly trip cards and disruption status                 |
| Traveller trip           | `/trip/:code`                                  | Itinerary, recovery action, hotel, policy and Trip Assistant         |
| Business overview        | `/company`                                     | Adoption, automation, effort, spend and disruption trends           |
| Operations board         | `/company/operations`                          | Live monitored trips and reset control                              |
| Staff trip detail        | `/company/trips/:code`                         | Technical itinerary, connection calculations and policy             |
| Recovery console         | `/company/trips/:code/recovery/:runId?`        | Timeline, offers, approval and retry controls                        |
| Metrics and audit        | `/company/audit`                               | Technical metrics, notifications and audit history                   |
| Scenario simulator       | `/company/simulator`                           | Demo scenarios and failure injection                                |

The simulator also shows persistent scenario execution history from the `scenario_executions`
table. History survives **Reset demo data**; if its trip/run was reset, the entry remains marked
`reset or removed`.

Every new simulator scenario automatically resets operational demo state before injecting its event.
This prevents an older flight-status fingerprint, disruption or recovery run from being reused,
while leaving scenario history intact.

---

## Layout

```
backend/    FastAPI service
  app/core/       the deterministic engine: timing, policy, scoring, state, idempotency,
                  detection, orchestrator
  app/providers/  mock + Amadeus flights, mock hotels, mock/SMTP/Twilio notifications
  app/ai/         explanation writer (template or Claude)
  app/api/        trips, events, recovery, policy, ops, stream, demo
  migrations/     Alembic
  tests/          pytest — 60+ cases over the engine, orchestrator and API
frontend/   React + TypeScript + Tailwind, served by nginx in production
docs/       API reference, architecture, demo guide, presentation outline
```

Full detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/API.md](docs/API.md) ·
[docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md) · [docs/PRESENTATION_OUTLINE.md](docs/PRESENTATION_OUTLINE.md)

---

## Running the tests

```
docker compose exec backend pytest -q
```

They cover the connection arithmetic, every policy rejection code, ranking stability, duplicate
event suppression, illegal state transitions, the full orchestrator saga including booking
fallback and partial failure, and the API end to end.

## Verifying the engine with nothing installed

If Docker, Postgres or a package index aren't available, the decision engine still runs. It depends
only on the standard library plus `python-dateutil`:

```
cd backend
python scripts/dry_run.py
python scripts/dry_run.py --scenario booking-failure
python scripts/dry_run.py --auto-cap 40000     # watch the approval gate hold
python scripts/dry_run.py --delay 0            # connection holds, no recovery
```

It drives the real timing, policy, scoring, provider and writer modules over the demo itinerary and
prints the timeline the console would show — no database, no network, no containers. Useful for
checking the arithmetic on a locked-down machine, and for seeing what changed when you edit a
weight or a threshold.

## Running without Docker

```
# backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL=postgresql+psycopg2://tdc:tdc@localhost:5432/tdc
export REDIS_URL=redis://localhost:6379/0     # optional; falls back to an in-process bus
alembic upgrade head && python -m app.seed
uvicorn app.main:app --reload

# frontend
cd frontend && npm install && npm run dev
```

Redis is optional in development — without it the event bus runs in-process, which is enough for a
single backend instance. It is required if you run more than one.

## Swapping the mocks for real services

Every provider sits behind a small Protocol in `backend/app/providers/base.py`, so switching is a
matter of environment variables:

```
FLIGHT_PROVIDER=amadeus
AMADEUS_CLIENT_ID=...
AMADEUS_CLIENT_SECRET=...

NOTIFICATION_PROVIDER=smtp     # or twilio
AI_PROVIDER=anthropic
ANTHROPIC_API_KEY=...
```

The Amadeus client is written against the real endpoints — OAuth token caching, flight-offers
search, offer pricing for revalidation, and flight-orders for booking with an idempotency key. The
engine above it does not change.

Live tracking and shopping providers are independent, so the preserved mock database remains
available when an external API fails:

```env
FLIGHT_STATUS_PROVIDER=aviationstack
FLIGHT_SEARCH_PROVIDER=rapidapi
HOTEL_SEARCH_PROVIDER=rapidapi
AVIATIONSTACK_API_KEY=...
RAPIDAPI_KEY=...
```

`POST /api/external/trips/{trip_code}/refresh-status` performs a manual Aviationstack refresh and
passes a changed status through the existing disruption detector. `POST /api/external/search/flights`
and `/api/external/search/hotels` return normalized, read-only shopping results. External calls and
response snapshots are stored separately; existing trips, scenarios and mock inventories are not
deleted or overwritten.

---

## Design notes

The interface borrows from airline operations rather than from consumer travel apps. The recurring
element is the **flight progress strip**: a card with a coloured status edge and monospace data,
after the paper strips controllers slide across a board. Flights, recovery steps and candidate
offers are all strips, so one visual idea carries the whole application. Times, prices, scores and
identifiers are set in IBM Plex Mono with tabular figures so columns line up and changes are easy
to spot; headings are Space Grotesk, body text is Inter. Colour is used strictly as signal —
amber for tight, red for broken, green for recovered, indigo for anything the machine is doing
right now.
