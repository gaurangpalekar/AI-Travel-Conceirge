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

There are two interfaces on the same backend:

| | URL | For |
| --- | --- | --- |
| **Traveller** | http://localhost:5173/ | Their bookings, and the one decision they need to make |
| **Staff** | http://localhost:5173/company | Business metrics, live operations, audit, simulator |

To see the whole story: open **/company/simulator**, run *Missed connection*, then switch to the
traveller view at **/** — the disruption is waiting there with a **Find me a new flight** button.

| Service        | URL                                    |
| -------------- | -------------------------------------- |
| Console        | http://localhost:5173                  |
| API            | http://localhost:8000/api/health       |
| OpenAPI / docs | http://localhost:8000/docs             |

Nothing needs an account, an API key or a credit card. Mock providers are the default and are
deterministic: the same scenario produces the same run every time.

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
are ordinary code with unit tests. The language model is used for exactly two things: explaining a
disruption in a sentence, and wording the traveller's message. It is never allowed to choose a
flight, and it cannot change a number — with `AI_PROVIDER=template` (the default) it isn't called
at all and the wording is generated from templates instead.

---

## The traveller interface

Warm surfaces, a boarding-pass motif, no engine vocabulary anywhere. Someone whose connection has
just collapsed should not have to read the word "orchestrator".

| Screen | Where | What it shows |
| --- | --- | --- |
| My trips | `/` | Bookings as boarding passes, with anything needing attention flagged |
| Trip | `/trip/:code` | The journey, the disruption in plain language, and one clear action |
| Rebooking | same screen | Live progress in traveller words, then the new flight and reference |
| Why this flight | same screen | Every option considered, and **why each one was ruled out** |
| Profile | avatar icon, top right | Contact details and every rule, in a slide-over |

Policy lives here, not on the staff console. It is the traveller's money and the traveller's
comfort, so they set it; staff can read what is in force on the trip screen but do not edit it.
The trip page shows the rules as a read-only summary; editing happens in the profile panel, so
you never lose your place in a trip you are reading.

**The pass reissues.** When a rebooking completes, the boarding pass rewrites itself: new flight
numbers, the superseded arrival struck through beside the new one, a *reissued* stamp on the stub
and the new booking reference in place of the old locator.

**The consent gate.** Ananya's policy asks to be consulted before money is spent, so a disruption is
detected and published immediately but nothing is searched until she presses *Find me a new flight*.
Vikram's policy grants full autonomy, so his recovery runs the moment it is detected. Both are the
same engine; the difference is one flag on the policy, editable on the staff policy screen.

## The staff interface

The control-tower language: flight progress strips, monospace data, everything auditable.

| Screen | Where | What it shows |
| --- | --- | --- |
| Overview | `/company` | Adoption, automation rate, agent hours saved, spend, demand over time |
| Operations | `/company/operations` | Every monitored trip, live status, open disruptions |
| Trip detail | `/company/trips/:code` | Itinerary strips, connection arithmetic, hotel, policy in force |
| Recovery timeline | `/company/trips/:code/recovery` | Each step as it happens over SSE, plus top three alternatives and everything rejected |
| Audit | `/company/audit` | Success rate, durations, rejection reasons, full audit log, outbox |
| Simulator | `/company/simulator` | Seven scenarios and per-run failure injection |

Recovery confirmation, partial failure, escalation and the approval gate all surface in place on the
recovery screen, and in traveller language on the traveller's trip page.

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
