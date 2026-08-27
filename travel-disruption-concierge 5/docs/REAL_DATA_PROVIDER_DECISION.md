# Real-data provider decision

Status: proposed and accepted for implementation planning; no provider integration has been enabled yet.

## Provider roles

- Aviationstack is the chosen flight-status source.
- Flight status is refreshed manually in the first version to protect the free monthly quota.
- A selected RapidAPI flight-shopping provider will supply searchable flight schedules and prices.
- A selected RapidAPI hotel-shopping provider will supply hotel availability and prices.
- Gemini/template agents may interpret requirements, compare results and explain recommendations.
- Deterministic backend services continue to own validation, ranking constraints, confirmation and booking execution.

## Non-negotiable fallback rule

The existing PostgreSQL database, seeded trip, mock flight inventory, mock hotel inventory, scenario
simulator and disruption-recovery logic must not be deleted or replaced.

Each external integration must be controlled by an independent provider setting:

```text
FLIGHT_STATUS_PROVIDER=aviationstack|mock
FLIGHT_SEARCH_PROVIDER=rapidapi|mock
HOTEL_SEARCH_PROVIDER=rapidapi|mock
BOOKING_PROVIDER=simulated|external
```

If an external service is unavailable, out of quota or disabled, the application may use the mock
provider only when the screen clearly labels the result as demo data. It must never present mock
inventory as live data.

## First implementation sequence

1. Add Aviationstack manual status refresh, caching, usage tracking and event normalisation.
2. Evaluate candidate RapidAPI flight and hotel APIs using recorded contract tests.
3. Add provider adapters that translate external responses into the application's internal models.
4. Persist external search sessions and raw offers with expiry times.
5. Present combined flight and hotel recommendations without booking.
6. Add explicit traveller confirmation and revalidation.
7. Keep booking simulated until the chosen providers offer supported reservation/booking endpoints.
8. Add payments only after booking ownership, cancellation, refund and supplier terms are resolved.

## Selection gate for RapidAPI providers

Do not select an API based only on its marketplace name or rating. Verify:

- the API is legally usable for this project;
- the provider identifies its upstream data source;
- responses contain stable offer or property IDs;
- prices include currency, taxes and fees;
- rate limits and overage charges are acceptable;
- search supports the required routes, dates, passengers, rooms and locations;
- an offer can be rechecked before confirmation;
- the provider distinguishes search/deep-link results from actual booking capability;
- uptime and response schemas are stable in repeated tests;
- secrets remain backend-only.

## Data ownership

- Internal trips, travellers, policies, disruptions, recovery runs, notifications and audit records
  remain in PostgreSQL.
- External responses are stored as snapshots with provider name, retrieval time, expiry time and
  source reference.
- Existing internal IDs remain canonical; external IDs are stored as provider references.
- Provider changes must not require deleting or recreating internal trip history.
