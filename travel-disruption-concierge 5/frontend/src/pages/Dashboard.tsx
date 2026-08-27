import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { Empty, ErrorNote, Eyebrow, Loading, MetricTile, Section, Strip, Badge, runTone, statusTone } from "../components/primitives";
import { useEventStream } from "../hooks/useEventStream";
import { api } from "../lib/api";
import { dateIn, timeIn, titleise } from "../lib/format";
import type { Metrics, Trip } from "../types";
import { DEFAULT_TRIP } from "../lib/trip-context";
import TripAssistant from "../components/TripAssistant";

export default function Dashboard() {
  const [trips, setTrips] = useState<Trip[] | null>(null);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [error, setError] = useState("");
  const navigate = useNavigate();

  const load = useCallback(() => {
    Promise.all([api.trips(), api.metrics()])
      .then(([t, m]) => {
        setTrips(t);
        setMetrics(m);
        setError("");
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  useEffect(load, [load]);

  // The dashboard follows the demo trip so disruptions appear without a refresh.
  const { status } = useEventStream(DEFAULT_TRIP, load);

  if (error) return <ErrorNote message={error} />;
  if (!trips || !metrics) return <Loading label="Loading trips" />;

  const disrupted = trips.filter((t) => t.status === "DISRUPTED" || t.status === "AT_RISK");

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Eyebrow>Operations desk</Eyebrow>
          <h1 className="font-display text-3xl font-bold tracking-tight">Monitored itineraries</h1>
          <p className="mt-1 text-sm text-slate">
            Live flight status is assessed against each traveller's policy on arrival.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span
            className={`h-2 w-2 rounded-full ${
              status === "live" ? "animate-pulsedot bg-signal-green" : "bg-slate-muted"
            }`}
          />
          <span className="font-mono text-[11px] uppercase tracking-widest text-slate-muted">
            feed {status}
          </span>
        </div>
      </header>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <MetricTile label="Trips monitored" value={metrics.trips.total} />
        <MetricTile
          label="Open disruptions"
          value={disrupted.length}
          tone={disrupted.length ? "red" : "green"}
          hint={disrupted.length ? "recovery running" : "all connections legal"}
        />
        <MetricTile
          label="Recoveries completed"
          value={metrics.runs.completed}
          tone="green"
          hint={`${metrics.runs.success_rate_pct}% of finished runs`}
        />
        <MetricTile
          label="Median recovery"
          value={metrics.runs.avg_duration_seconds ? `${metrics.runs.avg_duration_seconds}s` : "—"}
          hint="detection to notification"
        />
      </div>

      <Section title="Trips" eyebrow={`${trips.length} records`}>
        {trips.length === 0 ? (
          <Empty
            title="No trips seeded"
            body="Reset the demo data to load the Mumbai → Delhi → London itinerary."
            action={
              <button className="btn-primary" onClick={() => api.reset().then(load)}>
                Reset demo data
              </button>
            }
          />
        ) : (
          <div className="space-y-2">
            {trips.map((trip) => {
              const legs = trip.flights.filter((f) => f.status !== "REBOOKED");
              const first = legs[0];
              const last = legs[legs.length - 1];
              return (
                <Strip
                  key={trip.id}
                  tone={statusTone(trip.status)}
                  onClick={() => navigate(`/trips/${trip.code}`)}
                >
                  <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
                    <div className="min-w-[12rem]">
                      <Eyebrow>
                        {trip.code} · {trip.record_locator}
                      </Eyebrow>
                      <p className="font-display text-base font-semibold">
                        {trip.origin} → {trip.destination}
                      </p>
                      <p className="text-xs text-slate">
                        {trip.traveller.full_name} · {trip.traveller.loyalty_tier} ·{" "}
                        {titleise(trip.purpose)}
                      </p>
                    </div>

                    <div className="flex items-baseline gap-6">
                      <div>
                        <Eyebrow>Departs</Eyebrow>
                        <p className="font-mono text-sm tabular">
                          {first ? `${timeIn(first.estimated_departure, first.origin_tz)}` : "--:--"}
                        </p>
                        <p className="font-mono text-[11px] text-slate-muted">
                          {first ? dateIn(first.estimated_departure, first.origin_tz) : ""}
                        </p>
                      </div>
                      <div>
                        <Eyebrow>Arrives</Eyebrow>
                        <p className="font-mono text-sm tabular">
                          {last ? `${timeIn(last.estimated_arrival, last.destination_tz)}` : "--:--"}
                        </p>
                        <p className="font-mono text-[11px] text-slate-muted">
                          {last ? dateIn(last.estimated_arrival, last.destination_tz) : ""}
                        </p>
                      </div>
                      <div>
                        <Eyebrow>Legs</Eyebrow>
                        <p className="font-mono text-sm tabular">{legs.length}</p>
                      </div>
                    </div>

                    <div className="flex flex-col items-end gap-1.5">
                      <Badge tone={statusTone(trip.status)}>{titleise(trip.status)}</Badge>
                      {trip.latest_run && (
                        <Badge tone={runTone(trip.latest_run.state)}>
                          run {titleise(trip.latest_run.state)}
                        </Badge>
                      )}
                    </div>
                  </div>
                </Strip>
              );
            })}
          </div>
        )}
      </Section>

      {disrupted.length > 0 && (
        <Section title="Needs attention" eyebrow="Active recoveries">
          <div className="space-y-2">
            {disrupted.map((trip) => (
              <Link
                key={trip.id}
                to={`/trips/${trip.code}/recovery`}
                className="block rounded-md border border-signal-red/25 bg-signal-redSoft px-4 py-3 transition-colors hover:bg-[#f7ded9]"
              >
                <p className="font-display text-sm font-semibold text-signal-red">
                  {trip.code} — {trip.open_disruptions ?? 0} open disruption(s)
                </p>
                <p className="mt-0.5 text-xs text-signal-red/80">
                  Open the live recovery timeline →
                </p>
              </Link>
            ))}
          </div>
        </Section>
      )}

      {trips.length > 0 && <TripAssistant trips={trips} />}
    </div>
  );
}
