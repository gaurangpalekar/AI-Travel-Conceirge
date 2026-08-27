# Presentation outline

Fifteen minutes: ten of talk and live demo, five of questions. The demo is the argument — slides
exist only to frame it.

---

### 1 · The problem, in one number (45 sec)

A missed connection costs an airline or a TMC hours of agent time and costs the traveller their
evening. The expensive part is not the rebooking; it is the forty minutes between the flight
slipping and anyone noticing.

Say the demo case out loud: *Mumbai to London via Delhi. The first leg lands seventy minutes late.
The onward flight leaves in twenty minutes and needs an hour.*

### 2 · Why this is not just "call an LLM" (1 min)

The naive version asks a model to rebook the traveller. That system cannot be tested, cannot be
audited, and will eventually spend real money on a flight nobody sanctioned.

**The rule here: code decides, the model narrates.** Timing, policy, ranking, booking status,
idempotency and state transitions are deterministic and unit-tested. The model writes two strings —
the explanation and the traveller's message — and is not permitted to change a number.

Show the connection arithmetic on screen:

```
20 available − (60 MCT + 15 transfer + 10 buffer) = −65 minutes → MISSED
```

Anyone in the room can check that. That is the point.

### 3 · Live: the core recovery (4 min)

Run *Missed connection* from the demo screen and narrate the timeline as it arrives:

- 70 minutes of delay is **under** the delay threshold — the connection check is what catches it
- 19 alternatives searched, 11 within policy, 8 rejected **with reasons on screen**
- ranked on five weighted factors, breakdown visible per candidate
- rank 1 fails revalidation — the price moved, so it is dropped rather than booked
- rank 2 books inside the automation ceiling
- itinerary rewritten, hotel moved, traveller notified

End on the confirmation panel showing the actual message sent.

### 4 · Live: when it goes wrong (2½ min)

Pick two, quickly:

- **Booking failure** — transient error retried with the same idempotency key, permanent error
  abandoned, falls through to rank 3
- **Hotel failure** — `PARTIAL_SUCCESS`: the flight stands, a manual action is raised, and the
  retry button closes it out
- **Approval gate** — lower the auto-rebooking ceiling and watch the engine stop rather than
  overspend

The line to land: *the interesting engineering is in the failure paths, and every one of them is
visible in the interface.*

### 5 · How it is built (1½ min)

One diagram. FastAPI, PostgreSQL, Redis, React, Docker Compose. The deterministic engine in the
middle; providers behind Protocols so the mocks swap for Amadeus, SMTP or Twilio with an
environment variable; server-sent events with replay so a browser joining mid-run sees the whole
story; an append-only audit log with correlation ids.

Mention the test suite: sixty-plus cases covering the arithmetic, every rejection code, ranking
stability, duplicate suppression, illegal state transitions and the full saga.

### 6 · What I would do next (30 sec)

Move recovery onto a durable queue so it survives a restart; poll a real feed instead of waiting to
be pushed to; put a payment authorisation behind the approval gate; add per-traveller auth and PII
redaction in the audit log.

### 7 · Questions

---

## Anticipated questions

**"What if the model hallucinates a flight?"**
It cannot. It never sees the candidate list as a decision — selection happens in `scoring.py` and
`policy.py`, and the booking call takes an offer id chosen by that code. Turn the model off
entirely with `AI_PROVIDER=template` and the behaviour is identical apart from the wording.

**"How do you stop it double-booking?"**
Three layers: delivery-level idempotency on the inbound event, an event key derived from the flight
and its current estimated arrival, and a unique idempotency key on both the recovery run and every
booking attempt. The duplicate-event scenario demonstrates it.

**"Is the demo scripted?"**
It is deterministic, which is not the same thing. Failure injection lives in a configuration table
you can see and change on the demo screen; the ranking is real arithmetic over 19 real candidate
records. Change a weight or a budget on the policy screen and the outcome changes accordingly.

**"How would this scale?"**
Endpoints are stateless; the bus is Redis pub/sub. The limits today are the in-process background
task and the absence of row-level locking on a run — both are named in the architecture document
along with what replaces them.

**"Why 120 minutes for a delay?"**
It is a configurable threshold, not a law. The more interesting detection is the connection check,
which fires at 70 minutes of delay precisely because the threshold alone would have missed it.
