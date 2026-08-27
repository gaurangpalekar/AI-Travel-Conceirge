# Proposed Multi-Agent Recovery Architecture

## 1. Objective

Replace the demo's hard-coded recovery sequence with a provider-backed, user-controlled recovery
workflow:

1. ingest live flight-status information;
2. detect disruptions deterministically;
3. use an impact-analysis agent to explain what the disruption means for this passenger;
4. wait for the passenger to click **Find rebooking options**;
5. search real inventory and evaluate feasible alternatives;
6. use an option-advisor agent to explain trade-offs and recommend an option;
7. show policy compliance for every option;
8. book only the option explicitly selected by the passenger;
9. keep every step visible, durable and auditable.

The system is multi-agent for reasoning and explanation. It is not agent-controlled for spending,
policy enforcement, inventory validation or booking.

## 2. Design rule

> Agents advise. Deterministic services validate and act.

An LLM can interpret a complicated itinerary well, explain second-order effects, and compare
trade-offs in passenger-friendly language. It should not decide whether a connection is legal,
invent an available fare, override company policy, or submit a booking.

All agent responses use versioned JSON schemas. The backend validates those responses, stores the
model/provider/prompt version, and falls back to deterministic templates if the model is
unavailable or returns invalid data.

## 3. System view

```mermaid
flowchart LR
    FS[Flight status provider] --> FI[Feed ingestion]
    FI --> DD[Deterministic disruption detector]
    DD --> DB[(PostgreSQL)]
    DD --> WF[Durable recovery workflow]

    WF --> IA[Impact Analysis Agent]
    IA --> IV[Impact validator]
    IV --> DB
    IV --> EV[Event stream]
    EV --> UI[React passenger console]

    UI -->|Find rebooking options| API[Recovery API]
    API --> WF
    WF --> TS[Trip Context Service]
    TS --> FP[Flight inventory provider]
    FP --> FE[Feasibility engine]
    FE --> PE[Policy evaluation engine]
    PE --> SE[Scoring engine]
    SE --> OA[Option Advisor Agent]
    OA --> OV[Recommendation validator]
    OV --> DB
    OV --> EV

    UI -->|Book selected option| API
    API --> BC[Booking command handler]
    BC --> RV[Price and availability revalidation]
    RV --> PG[Policy and approval gate]
    PG -->|allowed| FP
    PG -->|approval needed| UI
    FP --> HU[Hotel/update providers]
    HU --> NS[Notification service]
    NS --> EV
```

## 4. Components

### 4.1 Provider ingestion

`FlightStatusProvider` polls or receives webhooks from a real provider. A provider adapter converts
vendor payloads into the existing canonical `FlightStatusEvent` schema.

Responsibilities:

- verify webhook signatures or poll authentication;
- normalize status, terminals and UTC timestamps;
- deduplicate provider events;
- store the raw payload separately for audit/debugging;
- publish a canonical event for disruption detection.

The current `POST /api/events/flight-status` remains useful as the internal canonical ingestion
endpoint. Amadeus or another feed should be an adapter in front of it, not a second business-rules
implementation.

### 4.2 Deterministic disruption detector

The current timing and detection modules remain the authority for:

- cancellations;
- delays above a configured threshold;
- missed or unsafe connections;
- downstream legs affected by the disruption.

The detector creates a `DisruptionEvent` and starts only the **impact-analysis** portion of a
recovery workflow. It does not automatically search or book.

### 4.3 Recovery workflow orchestrator

Use a durable workflow engine in production (Temporal is the recommended fit). A database-backed
state machine can be used for the first implementation, but FastAPI background tasks should not be
the final runtime because a process restart can lose active work.

The orchestrator:

- owns the recovery state machine;
- invokes agents and deterministic tools;
- pauses at user interaction points;
- applies timeouts, retries and idempotency keys;
- persists every transition before publishing it;
- never allows an agent to call a booking provider directly.

Proposed states:

```text
DISRUPTION_DETECTED
  -> ANALYZING_IMPACT
  -> IMPACT_READY
  -> AWAITING_REBOOK_REQUEST
  -> SEARCHING_OPTIONS
  -> EVALUATING_POLICIES
  -> OPTIONS_READY
  -> AWAITING_USER_SELECTION
  -> REVALIDATING_SELECTION
  -> AWAITING_APPROVAL          (only when required)
  -> BOOKING
  -> UPDATING_TRIP
  -> NOTIFYING
  -> COMPLETED | PARTIAL_SUCCESS | FAILED
```

### 4.4 Trip Context Service

Build one immutable, versioned `TripRecoveryContext` for each analysis/search:

- passenger and accessibility needs;
- full original itinerary and booking references;
- live flight status;
- disruption facts produced by the detector;
- connection and airport-transfer constraints;
- hotel, rail, car and other downstream reservations;
- traveler/company policy;
- loyalty preferences;
- currency and budget;
- provider timestamp and context version.

Agents receive only the minimum necessary context. Sensitive passenger and payment data must not be
included in prompts.

### 4.5 Impact Analysis Agent

Purpose: explain the passenger-specific consequences of the detected disruption.

Inputs:

- `TripRecoveryContext`;
- deterministic disruption facts;
- affected-segment list;
- validated connection calculations.

Structured output:

```json
{
  "summary": "The delayed Mumbai flight makes the Delhi connection unreachable.",
  "affected_items": [
    {
      "type": "FLIGHT",
      "reference_id": "flight-id",
      "impact": "Connection will be missed",
      "severity": "CRITICAL",
      "evidence_ids": ["connection-assessment-id"]
    }
  ],
  "passenger_actions": [],
  "uncertainties": []
}
```

The agent may identify downstream consequences that deserve attention. Every factual claim must
refer to an input evidence ID. The backend rejects unsupported references and recalculates all
numeric claims.

### 4.6 Inventory Search and Feasibility Engine

This is a service, not an LLM agent.

When the passenger clicks **Find rebooking options**, it:

- derives search windows and reachable departure times;
- searches the flight provider;
- normalizes provider offers;
- rejects stale, unreachable or structurally invalid itineraries;
- stores the raw provider offer and a normalized snapshot;
- calculates arrival delay, journey duration, stops, connection slack and total cost.

An agent must never fabricate the candidate list. It can only analyze candidates returned by this
service.

### 4.7 Policy Evaluation Engine

Run the existing policy engine over every feasible candidate, but return per-rule results instead
of only a valid/rejected summary.

Example:

```json
{
  "offer_id": "offer-123",
  "overall": "SOFT_FAIL",
  "compliance_score": 0.82,
  "rules": [
    {
      "policy_code": "MAX_TOTAL_PRICE",
      "kind": "HARD",
      "status": "PASS",
      "actual": 28750,
      "limit": 35000,
      "unit": "INR"
    },
    {
      "policy_code": "PREFERRED_AIRLINE",
      "kind": "SOFT",
      "status": "FAIL",
      "actual": "BA",
      "preferred": ["AI", "UK"]
    }
  ]
}
```

Policy types:

- **hard constraint**: option cannot be booked without a formal override;
- **approval constraint**: option can be shown but requires approval;
- **soft preference**: affects ranking and explanation but does not block booking.

Do not describe policy compliance as a vague percentage alone. Show each rule, actual value,
threshold and pass/fail status. A weighted percentage can be supplementary.

### 4.8 Deterministic Scoring Engine

Produce multiple transparent rankings rather than claiming there is one objectively optimal trip:

- lowest total cost;
- earliest final arrival;
- least disruption to downstream schedule;
- best policy fit;
- balanced recommendation using configured weights.

The score breakdown remains deterministic and reproducible. This avoids a model changing its choice
between identical requests.

### 4.9 Option Advisor Agent

Purpose: explain the validated candidates and their passenger-specific trade-offs.

Inputs:

- normalized offer snapshots;
- deterministic metrics and score breakdowns;
- per-rule policy results;
- downstream schedule impacts;
- impact-analysis output.

Structured output:

```json
{
  "recommended_offer_id": "offer-123",
  "reason_codes": ["EARLIEST_FEASIBLE", "WITHIN_BUDGET", "PRESERVES_HOTEL"],
  "summary": "This option arrives earliest without breaking the hotel check-in window.",
  "option_explanations": [
    {
      "offer_id": "offer-123",
      "advantages": ["Arrives 3h 20m earlier than the cheapest option"],
      "tradeoffs": ["Costs INR 2,400 more"],
      "policy_note": "Passes all hard rules and 4 of 5 preferences"
    }
  ],
  "uncertainties": []
}
```

Validation requirements:

- `recommended_offer_id` must be in the supplied candidate set;
- no recommendation may have a hard policy failure;
- every number displayed comes from deterministic fields, not generated prose;
- invalid output falls back to the deterministic balanced ranking.

### 4.10 Booking command handler

Booking starts only from `POST /api/recovery/runs/{run_id}/book` with an `offer_id`,
`offer_snapshot_version`, and user identity.

Before spending:

1. authorize the user for the trip;
2. verify the workflow is awaiting selection;
3. verify the selected offer belongs to that run;
4. re-run hard policy and approval checks;
5. revalidate live price, seats and itinerary with the provider;
6. show a confirmation if price or itinerary changed;
7. book with an idempotency key;
8. persist provider response and update the itinerary;
9. update affected hotel/ground reservations;
10. notify the passenger.

Payment tokens and passenger PII go directly to provider services. They never pass through an LLM.

## 5. Agent runtime

Use one `AgentGateway` abstraction:

```python
class AgentGateway(Protocol):
    def run(self, task: AgentTask, response_schema: type[T]) -> AgentResult[T]: ...
```

`AgentTask` includes:

- task type and schema version;
- system prompt version;
- redacted context;
- allowed evidence IDs;
- timeout and token budget;
- correlation ID.

`AgentResult` records:

- validated structured output;
- provider and model;
- prompt/schema version;
- latency and token usage;
- fallback status;
- input/output hashes for audit.

The first version needs two specialized agents, not a free-form network of agents:

1. `ImpactAnalysisAgent`
2. `OptionAdvisorAgent`

The orchestrator is application code, not a third LLM agent.

## 6. API changes

```text
POST /api/provider-events/flight-status
  Ingest provider webhook or normalized status event.

GET /api/recovery/runs/{run_id}/impact
  Return disruption facts and validated agent impact analysis.

POST /api/recovery/runs/{run_id}/search
  User-triggered option search. Idempotent.

GET /api/recovery/runs/{run_id}/offers
  Return offers, metrics, per-policy results and recommendation.

POST /api/recovery/runs/{run_id}/book
  Book the explicitly selected offer after revalidation.

POST /api/recovery/runs/{run_id}/confirm-change
  Confirm a price/itinerary change discovered during revalidation.

POST /api/recovery/runs/{run_id}/approve
  Approve an option that crosses an approval rule.

GET /api/recovery/runs/{run_id}
GET /api/stream/trips/{trip_code}
  Continue to provide durable state plus live progress.
```

All mutation endpoints accept an `Idempotency-Key` header.

## 7. Data-model additions

Keep the current recovery, step, offer, booking and audit tables. Add:

- `provider_events`: raw payload, normalized payload, signature status, provider event ID;
- `trip_context_snapshots`: immutable versioned context used for each agent/search run;
- `agent_runs`: task, model, prompt/schema versions, hashes, status, latency, usage, errors;
- `agent_evidence_links`: claims linked to deterministic evidence IDs;
- `offer_policy_results`: one record per offer per policy rule;
- `offer_snapshots`: immutable provider response used for display and selection;
- `user_commands`: search/book/approve command, actor and idempotency key;
- `booking_revalidations`: old/new price and itinerary, expiry and confirmation status.

## 8. Orchestration and user updates

Every workflow activity creates or completes a `RecoveryStep`, commits it, and then publishes an
event. The UI renders persisted state first and uses SSE only as an update signal.

Useful event types:

```text
disruption.detected
impact.analysis.started
impact.analysis.ready
search.started
search.provider.completed
policy.evaluation.completed
recommendation.ready
selection.received
revalidation.changed
approval.required
booking.started
booking.confirmed
trip.updated
notification.sent
run.failed
```

## 9. Failure and safety behavior

| Failure | Required behavior |
| --- | --- |
| Agent timeout/invalid JSON | Use deterministic fallback; label explanation as unavailable |
| Flight provider unavailable | Retry with backoff; keep run resumable; show provider outage |
| No feasible candidates | End search without booking; create manual-assistance action |
| Offer expires | Re-search or ask user to select again |
| Price/itinerary changes | Never silently accept; show delta and request confirmation |
| Hard policy failure | Block booking unless an authorized override flow exists |
| Duplicate click/webhook | Return the result associated with the same idempotency key |
| Backend restart | Resume workflow from last completed durable activity |
| Booking succeeds but response is lost | Query provider using idempotency key before retrying |
| Hotel update fails | Keep flight booking; mark partial success and raise manual action |

## 10. Mapping from the current codebase

| Current component | Keep/change |
| --- | --- |
| `core/detection.py`, `core/timing.py` | Keep as deterministic authority |
| `core/policy.py` | Extend to emit one stored result per policy rule |
| `core/scoring.py` | Keep; add named ranking profiles |
| `providers/base.py` | Keep; add flight-status and offer-expiry contracts |
| `providers/amadeus_flight.py` | Reuse behind search/revalidate/book activities |
| `core/orchestrator.py` | Split into durable workflow activities and user pause points |
| `ai/writer.py` | Replace/extend with schema-driven `AgentGateway` |
| `api/events.py` | Stop auto-running full recovery; start impact analysis only |
| `api/recovery.py` | Add user-triggered search and explicit selected-offer booking |
| PostgreSQL audit/steps/offers | Keep and extend |
| Redis/SSE bus | Keep for live UI updates, not as workflow durability |

## 11. Recommended implementation sequence

1. Refactor the current orchestrator into explicit activities without changing behavior.
2. Change disruption handling to stop at `AWAITING_REBOOK_REQUEST`.
3. Add the search endpoint and make option generation user-triggered.
4. Add per-rule policy result persistence and frontend display.
5. Add explicit offer selection, revalidation and booking endpoints.
6. Add `AgentGateway`, schemas, fallbacks and the impact agent.
7. Add the option-advisor agent over validated candidates.
8. Move execution from FastAPI background tasks to Temporal.
9. Connect the real status feed and harden authentication, PII handling and observability.

This ordering deliberately makes the user-controlled booking workflow correct before adding model
reasoning. It also permits testing every step with the template/fallback agent.
