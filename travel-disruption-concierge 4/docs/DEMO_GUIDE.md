# Demo guide

Twelve minutes, seven scenarios. Everything below is reproducible: the mock providers are
deterministic and failure injection is a fixed configuration row, never a random draw.

```
cp .env.example .env
docker compose up --build
```

Wait for `[entrypoint] starting api on :8000`, then open **http://localhost:5173**.

To slow the timeline down for a room, set `STEP_PAUSE_SECONDS=1.5` in `.env` before starting, or
raise the latency multiplier on the Demo screen.

---

## 0 · The setup (1 min)

Open `/company/operations`. Two trips are monitored. `TRIP-BOM-LHR-001` is Ananya Rao, Mumbai to London via
Delhi, tomorrow.

**Open the trip.** Two legs, and underneath them the connection assessment:

| | |
| --- | --- |
| Ground time available | 90 min |
| Minimum connection time | 60 min |
| Terminal transfer, DEL T2 → T3 | 15 min |
| Safety buffer | 10 min |
| **Slack** | **+5 min — TIGHT** |

Worth saying out loud: the itinerary is legal but has five minutes in hand. That is the setup for
everything that follows.

---

## 1 · The core case: a missed connection (4 min)

This is now a two-sided story, which is the point: the traveller sees one calm decision, the desk
sees the whole machine.

**Staff → Simulator → Run** on *Missed connection*. Because Ananya's policy asks before spending,
the run stops at `DETECTED`. The staff recovery screen says so and offers to start it on her behalf.

**Switch to the traveller view** (the *Traveller view* link, bottom left, or just `/`). Her trip is
flagged. Open it: the disruption is explained in plain language — she would land with 20 minutes to
connect and needs 85 — and there is one button, **Find me a new flight**.

Press it, and the same engine runs. Watch it in traveller words there, or switch back to the staff
recovery screen to watch the same run in engine terms.

The event says AI2984 will now land at 15:10 instead of 14:00 — 70 minutes late, which is *under*
the 120-minute delay threshold. No delay alarm fires. What fires is the connection check:

```
20 available − (60 + 15 + 10 required) = −65 minutes
```

Then watch the steps arrive over SSE (staff view):

1. **Assessing impact** — one flight and one hotel booking affected.
2. **Searching alternatives** — 19 itineraries returned.
3. **Applying traveller policy** — 11 survive, 8 rejected. Scroll to *Rejected by policy* and read
   the codes: one arrives at Gatwick when airport changes are off, one has an overnight layover in
   Bahrain, one leaves before the traveller can physically reach the gate, one is over budget, one
   has too many stops.
4. **Ranking** — cost, arrival, stops, airline preference and connection risk, each normalised and
   weighted. The score breakdown bars on each card show the contribution of every factor.
5. **Revalidating rank 1** — the fare on TDC-AI0161 no longer holds. The engine drops it rather
   than booking a price that has moved.
6. **Revalidating rank 2** — TDC-BA0142 confirms at INR 71,582, inside the INR 75,000 automation
   ceiling.
7. **Booking** — confirmed, with the idempotency key visible on the step.
8. **Rewriting the itinerary** — the old leg is marked rebooked, the new one takes its place.
9. **Updating the hotel** — the Waterhouse is told to expect a later arrival.
10. **Notifying the traveller** — the message body is shown in full.

**On the traveller's side** the result is a new boarding-pass panel: the new flight, the reference,
and confirmation that the hotel was told. Below it, *Why this flight and not another* lists every
option considered — the ones that were also possible, and the ones ruled out with the reason in
plain English ("costs more than your limit", "lands at a different airport", "overnight layover").

**On the staff side**, recovery confirmation appears at the top: new flights, booking reference,
hotel updated, and the exact message that was sent. Go back to the trip screen — the itinerary now shows the
replacement leg in green and the original struck through under *Replaced legs*.

Nothing was approved by a human at any point.

---

## 2 · Booking failure and fallback (1½ min)

**Demo → Run** on *Booking failure*.

Rank 1 fails to book — transiently on the first attempt, so the engine retries with the same
idempotency key, then permanently, so it gives up on that candidate. Rank 2 does the same. Rank 3
books.

The point: three candidates attempted, five booking attempts, two failed booking rows kept for the
audit, one confirmed. The traveller sees none of it.

---

## 3 · Partial failure: flight yes, hotel no (1½ min)

**Demo → Run** on *Hotel failure*.

The flight is booked and confirmed, then the hotel provider refuses the update. The run finishes as
**PARTIAL_SUCCESS**, not as a failure, because the expensive, time-critical half succeeded.

The screen splits into *Done* and *Still open*, with an explicit manual action: call the hotel.
Press **Retry hotel update** — it succeeds, the manual action is struck through, and the run moves
to `COMPLETED`.

This is the honest answer to "what happens when half of it works".

---

## 4 · Nothing bookable (1 min)

**Demo → Run** on *No alternatives*.

The search returns nothing usable. The engine does not invent an option and does not sit silently:
it escalates, raises manual actions, tells the traveller their trip needs attention, and finishes
`FAILED_NO_OPTIONS` with the search counts preserved.

---

## 5 · The same event twice (1 min)

**Demo → Run** on *Duplicate event*.

The identical payload is delivered twice in one request. The response carries `"duplicate": true`
for the second. Check `/ops`: one disruption, one run, and an audit entry recording that a
duplicate was seen and suppressed.

Then note the subtlety: if the airline sends a *new* estimated arrival, the event key changes and
that is treated as new information. Repetition is suppressed; updates are not.

---

## 6 · The approval gate (1½ min)

Go to **Policy settings** and lower the auto-rebooking ceiling to **40000**. Save.

**Demo → Run** on *Missed connection* again.

This time the engine ranks, revalidates — and stops. The state is `AWAITING_APPROVAL` with a clear
reason: the best option costs more than the traveller's automation limit. Press **Approve and
book** and the saga resumes from exactly where it paused.

Autonomy with a spending limit is the difference between a demo and something an employer would
actually deploy.

---

## 7 · Metrics and audit (1 min)

**Operations.** Success rate, mean and p95 recovery duration, offers evaluated against offers
rejected with a breakdown by reason, booking retries, notifications.

Scroll to the audit log: every step, decision, rejection, booking attempt and policy change,
timestamped and stamped with a correlation id, so any single recovery can be reconstructed
completely months later.

---

## Resetting between runs

**Demo → Reset demo data**, or:

```
curl -X POST http://localhost:8000/api/demo/reset
```

## Doing it all from the command line

```bash
# fire the core scenario
curl -sX POST localhost:8000/api/demo/scenario/missed-connection \
  -H 'Content-Type: application/json' -d '{"trip_code":"TRIP-BOM-LHR-001"}' | jq

# watch it live
curl -N localhost:8000/api/stream/TRIP-BOM-LHR-001

# what happened
curl -s localhost:8000/api/trips/TRIP-BOM-LHR-001 | jq '.latest_run.state'
curl -s localhost:8000/api/metrics | jq
```

## If something looks wrong

| Symptom | Cause |
| --- | --- |
| Timeline does not move | SSE blocked by a proxy — check `feed live` in the header; the page still refetches |
| `no such trip` | Data was wiped; run **Reset demo data** |
| Connection reads `SAFE` not `TIGHT` | The safety buffer was edited on the policy screen |
| Every run ends `AWAITING_APPROVAL` | The auto-rebooking ceiling is still lowered from section 6 |


---

## 8 · The business case (1 min)

**Staff → Overview** (`/company`). This is the commercial view rather than the operational one:
travellers covered, disruptions handled, the share resolved with no human involvement, and the agent
hours that represents. Demand over time is charted against what was recovered; the policy rejection
breakdown shows where the traveller's own rules are costing them options.

One caveat to say out loud before anyone asks: **agent time saved is stated, not inferred.** It
assumes 42 minutes of manual handling per case the engine closed alone. That constant is
`MANUAL_HANDLING_MINUTES` in `app/api/ops.py` — replace it with the desk's real figure and every
derived total moves with it. Nothing here is a modelled projection.
