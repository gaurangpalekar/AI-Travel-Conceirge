import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ConnectionPanel, FlightStrip, HotelStrip } from "../../components/itinerary";
import { DisruptionAlert } from "../../components/recovery";
import {
  Badge,
  ErrorNote,
  Eyebrow,
  KeyValue,
  Loading,
  Section,
  runTone,
  statusTone,
} from "../../components/primitives";
import { useEventStream } from "../../hooks/useEventStream";
import { api } from "../../lib/api";
import { money, titleise } from "../../lib/format";
import type { Trip } from "../../types";

export default function TripDetail() {
  const { code = "" } = useParams();
  const [trip, setTrip] = useState<Trip | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api
      .trip(code)
      .then((t) => {
        setTrip(t);
        setError("");
      })
      .catch((e: Error) => setError(e.message));
  }, [code]);

  useEffect(load, [load]);
  const { status } = useEventStream(code, load);

  if (error) return <ErrorNote message={error} />;
  if (!trip) return <Loading label="Loading itinerary" />;

  const openDisruption = trip.disruptions?.find((d) => !d.acknowledged) ?? trip.disruptions?.[0];
  const run = trip.latest_run;
  const activeLegs = trip.flights.filter((f) => f.status !== "REBOOKED");
  const replacedLegs = trip.flights.filter((f) => f.status === "REBOOKED");

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Eyebrow>
            {trip.code} · {trip.record_locator}
          </Eyebrow>
          <h1 className="font-display text-3xl font-bold tracking-tight">
            {trip.origin} → {trip.destination}
          </h1>
          <p className="mt-1 text-sm text-slate">
            {trip.traveller.full_name} · {trip.traveller.email} · {trip.traveller.loyalty_tier}
          </p>
        </div>
        <div className="flex items-center gap-3">
          <Badge tone={statusTone(trip.status)}>{titleise(trip.status)}</Badge>
          <span className="font-mono text-[11px] uppercase tracking-widest text-slate-muted">
            feed {status}
          </span>
        </div>
      </header>

      {openDisruption && (
        <DisruptionAlert disruption={openDisruption} explanation={run?.explanation?.split("\n\n")[0]} />
      )}

      {run && (
        <div className="flex flex-wrap items-center gap-3 rounded-md border border-rule bg-white px-4 py-3">
          <Badge tone={runTone(run.state)}>{titleise(run.state)}</Badge>
          <span className="text-sm text-slate">
            {run.offers_seen} alternatives searched · {run.offers_valid} within policy ·{" "}
            {run.attempts} booking attempt(s)
          </span>
          <Link className="btn-ghost ml-auto" to={`/company/trips/${trip.code}/recovery/${run.id}`}>
            Open recovery timeline
          </Link>
        </div>
      )}

      <Section
        title="Itinerary"
        eyebrow={`${activeLegs.length} active leg(s)`}
        action={
          <Link className="btn-ghost" to={`/company/policy/${trip.code}`}>
            Policy settings
          </Link>
        }
      >
        <div className="space-y-2">
          {activeLegs.map((flight, index) => (
            <FlightStrip key={flight.id} flight={flight} index={index + 1} />
          ))}
        </div>
      </Section>

      {trip.connections && trip.connections.length > 0 && (
        <Section title="Connection assessment" eyebrow="Deterministic timing engine">
          <div className="space-y-2">
            {trip.connections.map((connection) => (
              <ConnectionPanel key={`${connection.inbound}-${connection.outbound}`} connection={connection} />
            ))}
          </div>
        </Section>
      )}

      {trip.hotels.length > 0 && (
        <Section title="Accommodation" eyebrow="Downstream bookings">
          <div className="space-y-2">
            {trip.hotels.map((hotel) => (
              <HotelStrip key={hotel.id} hotel={hotel} />
            ))}
          </div>
        </Section>
      )}

      {replacedLegs.length > 0 && (
        <Section title="Replaced legs" eyebrow="Superseded by recovery">
          <div className="space-y-2">
            {replacedLegs.map((flight, index) => (
              <FlightStrip key={flight.id} flight={flight} index={index + 1} />
            ))}
          </div>
        </Section>
      )}

      {trip.policy && (
        <Section title="Policy in force" eyebrow="Applied to every candidate">
          <div className="card grid gap-x-10 px-5 py-4 sm:grid-cols-2">
            <KeyValue k="Budget ceiling" v={money(trip.policy.max_price, trip.policy.currency)} />
            <KeyValue
              k="Auto-rebook ceiling"
              v={money(trip.policy.auto_rebook_max_price, trip.policy.currency)}
            />
            <KeyValue k="Minimum cabin" v={trip.policy.min_cabin} />
            <KeyValue k="Maximum stops" v={trip.policy.max_stops} />
            <KeyValue k="Preferred airlines" v={trip.policy.preferred_airlines.join(", ") || "—"} />
            <KeyValue k="Blocked airlines" v={trip.policy.blocked_airlines.join(", ") || "—"} />
            <KeyValue k="Maximum arrival delay" v={`${trip.policy.max_arrival_delay_minutes} min`} />
            <KeyValue k="Airport change" v={trip.policy.allow_airport_change ? "allowed" : "blocked"} />
            <KeyValue
              k="Overnight layover"
              v={trip.policy.allow_overnight_layover ? "allowed" : "blocked"}
            />
            <KeyValue k="Minimum connection" v={`${trip.policy.minimum_connection_minutes} min`} />
          </div>
        </Section>
      )}
    </div>
  );
}
