import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { BoardingPass, ConnectionNote, LegRow } from "../../components/customer/BoardingPass";
import {
  DisruptionNotice,
  EscalationCard,
  NewFlightCard,
  RebookProgress,
  RuledOut,
} from "../../components/customer/RebookFlow";
import { useEventStream } from "../../hooks/useEventStream";
import { api } from "../../lib/api";
import { money } from "../../lib/format";
import type { OfferRecord, Run, Trip } from "../../types";

export default function TripView() {
  const { code = "" } = useParams();
  const [trip, setTrip] = useState<Trip | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [offers, setOffers] = useState<{ valid: OfferRecord[]; rejected: OfferRecord[] } | null>(
    null,
  );
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const t = await api.trip(code);
      setTrip(t);
      const id = t.latest_run?.id;
      if (!id) {
        setRun(null);
        setOffers(null);
        return;
      }
      const [r, o] = await Promise.all([api.run(id), api.offers(id)]);
      setRun(r);
      setOffers({ valid: o.valid, rejected: o.rejected });
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  }, [code]);

  useEffect(() => {
    load();
  }, [load]);

  useEventStream(code, load);

  const rebook = async () => {
    if (!run) return;
    setStarting(true);
    try {
      await api.startRecovery(run.id);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setStarting(false);
    }
  };

  if (error && !trip) {
    return (
      <div className="mx-auto max-w-3xl rounded-2xl border border-signal-red/25 bg-signal-redSoft px-6 py-5">
        <p className="font-display text-sm font-semibold text-signal-red">
          We cannot load this trip
        </p>
        <p className="mt-1 font-mono text-xs text-signal-red">{error}</p>
      </div>
    );
  }

  if (!trip) {
    return <div className="mx-auto h-48 max-w-3xl animate-pulsedot rounded-2xl bg-linen shadow-pass" />;
  }

  const openDisruption = trip.disruptions?.find((d) => !d.acknowledged) ?? trip.disruptions?.[0];
  const legs = trip.flights.slice().sort((a, b) => a.sequence - b.sequence);
  const activeLegs = legs.filter((f) => f.status !== "REBOOKED");
  const awaitingConsent = run?.state === "DETECTED";
  const working =
    run !== null &&
    !["DETECTED", "COMPLETED", "PARTIAL_SUCCESS", "FAILED", "FAILED_NO_OPTIONS"].includes(run.state);
  const settled = run?.state === "COMPLETED" || run?.state === "PARTIAL_SUCCESS";
  const failed = run?.state === "FAILED" || run?.state === "FAILED_NO_OPTIONS";

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <Link
        to="/"
        className="inline-block font-mono text-[11px] uppercase tracking-[0.18em] text-slate-muted hover:text-accent"
      >
        ← All trips
      </Link>

      <BoardingPass trip={trip} compact />

      {openDisruption && !settled && !failed && (
        <DisruptionNotice
          disruption={openDisruption}
          onRebook={rebook}
          starting={starting || working}
          awaitingConsent={Boolean(awaitingConsent)}
        />
      )}

      {run && (working || settled || failed) && <RebookProgress run={run} />}

      {settled && run && <NewFlightCard run={run} />}
      {failed && run && <EscalationCard run={run} />}

      {(settled || failed) && offers && (
        <RuledOut
          rejected={offers.rejected}
          alternatives={offers.valid}
          selectedId={run?.selected_offer_id ?? null}
        />
      )}

      <section className="rounded-2xl bg-linen px-6 py-6 shadow-pass sm:px-8">
        <h2 className="mb-5 font-display text-xl font-semibold tracking-tight">Your journey</h2>
        {activeLegs.map((flight) => {
          const connection = trip.connections?.find((c) => c.inbound === flight.label);
          return (
            <div key={flight.id}>
              <LegRow flight={flight} />
              {connection && (
                <ConnectionNote
                  airport={connection.airport}
                  minutes={connection.available_minutes}
                  ok={connection.feasible}
                />
              )}
            </div>
          );
        })}

        {legs.some((f) => f.status === "REBOOKED") && (
          <details className="mt-2 border-t border-dashed border-rule pt-4">
            <summary className="cursor-pointer font-mono text-[11px] uppercase tracking-[0.16em] text-slate-muted">
              Replaced flights
            </summary>
            <div className="mt-4">
              {legs
                .filter((f) => f.status === "REBOOKED")
                .map((flight) => <LegRow key={flight.id} flight={flight} />)}
            </div>
          </details>
        )}
      </section>

      {trip.hotels.length > 0 && (
        <section className="rounded-2xl bg-linen px-6 py-6 shadow-pass sm:px-8">
          <h2 className="mb-4 font-display text-xl font-semibold tracking-tight">Where you stay</h2>
          {trip.hotels.map((hotel) => (
            <div key={hotel.id} className="flex flex-wrap items-baseline justify-between gap-3">
              <div>
                <p className="font-display text-base font-semibold">{hotel.hotel_name}</p>
                <p className="text-sm text-slate">
                  {hotel.city} · {hotel.check_in} to {hotel.check_out}
                </p>
              </div>
              <p
                className={`font-mono text-xs uppercase tracking-wider ${
                  hotel.status === "UPDATE_FAILED" ? "text-signal-red" : "text-signal-green"
                }`}
              >
                {hotel.status === "MODIFIED" ? "late arrival noted" : hotel.status.toLowerCase()}
              </p>
            </div>
          ))}
        </section>
      )}

      {trip.policy && (
        <section className="rounded-2xl border border-rule bg-sand px-6 py-5">
          <h2 className="font-display text-base font-semibold">Your rules</h2>
          <p className="mt-1 text-xs text-slate">
            These decide what we will and will not book on your behalf.
          </p>
          <div className="mt-4 grid gap-x-8 gap-y-2 sm:grid-cols-2">
            {[
              ["Most you will pay", money(trip.policy.max_price, trip.policy.currency)],
              [
                "Book without asking, up to",
                money(trip.policy.auto_rebook_max_price, trip.policy.currency),
              ],
              ["Cabin, at least", trip.policy.min_cabin.replace("_", " ").toLowerCase()],
              ["Stops, at most", String(trip.policy.max_stops)],
              ["Airlines you prefer", trip.policy.preferred_airlines.join(", ") || "no preference"],
              ["Overnight layovers", trip.policy.allow_overnight_layover ? "fine" : "no"],
            ].map(([k, v]) => (
              <div key={k} className="flex items-baseline justify-between gap-3 border-b border-rule/60 py-1.5">
                <span className="text-xs text-slate">{k}</span>
                <span className="font-mono text-sm tabular">{v}</span>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
