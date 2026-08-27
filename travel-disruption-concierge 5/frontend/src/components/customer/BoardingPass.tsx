import { dateIn, duration, timeIn } from "../../lib/format";
import type { Flight, Trip } from "../../types";

type Tone = "calm" | "warn" | "broken" | "fixed";

const EDGE: Record<Tone, string> = {
  calm: "from-accent/70 to-accent/30",
  warn: "from-signal-amber to-signal-amber/40",
  broken: "from-signal-red to-signal-red/40",
  fixed: "from-signal-green to-signal-green/40",
};

const LABEL: Record<Tone, string> = {
  calm: "On schedule",
  warn: "Running late",
  broken: "Needs attention",
  fixed: "Rebooked",
};

const LABEL_CLASS: Record<Tone, string> = {
  calm: "text-slate",
  warn: "text-signal-amber",
  broken: "text-signal-red",
  fixed: "text-signal-green",
};

export function toneForTrip(trip: Trip): Tone {
  if (trip.status === "DISRUPTED") return "broken";
  if (trip.status === "RECOVERED") return "fixed";
  if (trip.flights.some((f) => f.delay_minutes > 0 && f.status !== "REBOOKED")) return "warn";
  return "calm";
}

/**
 * A boarding pass, including the part that gets torn off. The notch and the
 * dashed perforation are real geometry rather than decoration: the stub is
 * where the identifiers live, which is where a traveller looks first.
 */
export function BoardingPass({
  trip,
  onOpen,
  compact = false,
}: {
  trip: Trip;
  onOpen?: () => void;
  compact?: boolean;
}) {
  const legs = trip.flights
    .filter((f) => f.status !== "REBOOKED")
    .sort((a, b) => a.sequence - b.sequence);
  const first = legs[0];
  const last = legs[legs.length - 1];
  const tone = toneForTrip(trip);
  const statusLabel = trip.purpose === "AI-booked trip" ? "Booked" : LABEL[tone];

  if (!first || !last) return null;

  // A rebooking rewrites the itinerary, so the pass must visibly reissue itself:
  // the superseded legs carry the times this pass used to show.
  const superseded = trip.flights
    .filter((f) => f.status === "REBOOKED")
    .sort((a, b) => a.sequence - b.sequence);
  const reissued = legs.some((f) => f.is_replacement);
  const wasArriving = superseded[superseded.length - 1]?.scheduled_arrival;
  const arrivalMoved =
    reissued &&
    wasArriving &&
    timeIn(wasArriving, last.destination_tz) !== timeIn(last.estimated_arrival, last.destination_tz);

  const totalMinutes = Math.round(
    (new Date(last.estimated_arrival).getTime() - new Date(first.estimated_departure).getTime()) /
      60000,
  );

  const body = (
    <div className="relative flex flex-col overflow-hidden rounded-2xl bg-linen shadow-pass sm:flex-row">
      <span className={`h-1.5 w-full bg-gradient-to-r sm:h-auto sm:w-1.5 sm:bg-gradient-to-b ${EDGE[tone]}`} />

      {/* main body */}
      <div className="flex-1 px-6 py-6 sm:px-8">
        <div className="flex items-start justify-between gap-4">
          <div>
            <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-slate-muted">
              {dateIn(first.estimated_departure, first.origin_tz)} · {trip.record_locator}
            </p>
            <p className={`mt-1 font-mono text-[11px] uppercase tracking-[0.18em] ${LABEL_CLASS[tone]}`}>
              {statusLabel}
            </p>
            <p className="mt-1.5 font-mono text-xs tabular text-slate">
              {legs.map((l) => l.label).join(" · ")}
            </p>
          </div>
          {trip.open_disruptions ? (
            <span className="flex h-6 w-6 items-center justify-center rounded-full bg-signal-red text-[11px] font-semibold text-white">
              {trip.open_disruptions}
            </span>
          ) : null}
        </div>

        <div className="mt-5 flex items-end gap-4 sm:gap-8">
          <div>
            <p className="font-display text-4xl font-bold leading-none tracking-tight sm:text-5xl">
              {first.origin}
            </p>
            <p className="mt-2 font-mono text-sm tabular text-slate">
              {timeIn(first.estimated_departure, first.origin_tz)}
            </p>
          </div>

          <div className="flex-1 pb-2">
            <div className="relative flex items-center">
              <span className="h-px flex-1 bg-rule" />
              {legs.length > 1 && (
                <span className="mx-1 flex flex-col items-center">
                  <span className="h-1.5 w-1.5 rounded-full bg-slate-muted" />
                  <span className="mt-1 font-mono text-[10px] text-slate-muted">
                    {first.destination}
                  </span>
                </span>
              )}
              <span className="h-px flex-1 bg-rule" />
              <svg
                viewBox="0 0 24 24"
                className="ml-1 h-4 w-4 shrink-0 fill-slate-muted"
                aria-hidden
              >
                <path d="M21 16v-2l-8-5V3.5A1.5 1.5 0 0 0 11.5 2 1.5 1.5 0 0 0 10 3.5V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5z" />
              </svg>
            </div>
            <p className="mt-1 text-center font-mono text-[10px] uppercase tracking-wider text-slate-muted">
              {legs.length === 1 ? "non-stop" : `${legs.length - 1} stop`} · {duration(totalMinutes)}
            </p>
          </div>

          <div className="text-right">
            <p className="font-display text-4xl font-bold leading-none tracking-tight sm:text-5xl">
              {last.destination}
            </p>
            <p className="mt-2 font-mono text-sm tabular text-slate">
              {arrivalMoved && wasArriving && (
                <s className="mr-2 text-slate-muted">
                  {timeIn(wasArriving, last.destination_tz)}
                </s>
              )}
              {timeIn(last.estimated_arrival, last.destination_tz)}
            </p>
          </div>
        </div>

        {!compact && (
          <div className="mt-6 flex flex-wrap gap-x-8 gap-y-3 border-t border-dashed border-rule pt-4">
            <Cell label="Passenger" value={trip.traveller.full_name} />
            <Cell label="Terminal" value={first.origin_terminal || "—"} />
            <Cell label="Class" value={first.cabin.replace("_", " ").toLowerCase()} />
          </div>
        )}
      </div>

      {/* perforated stub */}
      <div className="relative border-t border-dashed border-rule px-6 py-5 sm:w-44 sm:border-l sm:border-t-0 sm:px-6">
        <span className="absolute -top-2.5 left-1/2 h-5 w-5 -translate-x-1/2 rounded-full bg-sand sm:left-auto sm:right-full sm:top-1/2 sm:translate-x-1/2 sm:-translate-y-1/2" />
        <span className="absolute -bottom-2.5 left-1/2 h-5 w-5 -translate-x-1/2 rounded-full bg-sand sm:bottom-auto sm:left-auto sm:right-full sm:top-1/2 sm:translate-x-1/2 sm:translate-y-1/2 sm:hidden" />
        {reissued && (
          <span className="mb-3 inline-block rounded bg-signal-greenSoft px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider text-signal-green">
            reissued
          </span>
        )}
        <Cell label="Booking" value={legs.find((l) => l.is_replacement)?.pnr || trip.record_locator} mono />
        <div className="mt-3">
          <Cell label="Trip" value={trip.code.replace("TRIP-", "")} mono />
        </div>
        {onOpen && (
          <span className="mt-4 inline-block font-display text-sm font-semibold text-accent">
            View trip →
          </span>
        )}
      </div>
    </div>
  );

  if (!onOpen) return body;
  return (
    <button
      type="button"
      onClick={onOpen}
      className="block w-full rounded-2xl text-left transition-transform duration-200 hover:-translate-y-0.5"
    >
      {body}
    </button>
  );
}

function Cell({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return (
    <div>
      <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-slate-muted">{label}</p>
      <p className={`mt-0.5 text-sm ${mono ? "font-mono tabular" : "font-medium"}`}>{value}</p>
    </div>
  );
}

/** A single leg, shown inside the trip view. */
export function LegRow({ flight }: { flight: Flight }) {
  const late = flight.delay_minutes > 0;
  const replaced = flight.status === "REBOOKED";

  return (
    <div className={`flex gap-4 ${replaced ? "opacity-45" : ""}`}>
      <div className="flex flex-col items-center pt-1.5">
        <span
          className={`h-3 w-3 rounded-full border-2 border-linen ${
            replaced
              ? "bg-slate-muted"
              : flight.is_replacement
                ? "bg-signal-green"
                : late
                  ? "bg-signal-amber"
                  : "bg-accent"
          }`}
        />
        <span className="mt-1 w-px flex-1 bg-rule" />
      </div>

      <div className="flex-1 pb-6">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <p className="font-display text-base font-semibold">
            {flight.origin} → {flight.destination}
            <span className="ml-2 font-mono text-xs font-normal text-slate-muted">
              {flight.label}
            </span>
          </p>
          <p className="font-mono text-sm tabular">
            {late && (
              <s className="mr-2 text-slate-muted">
                {timeIn(flight.scheduled_departure, flight.origin_tz)}
              </s>
            )}
            {timeIn(flight.estimated_departure, flight.origin_tz)} —{" "}
            {timeIn(flight.estimated_arrival, flight.destination_tz)}
          </p>
        </div>
        <p className="mt-1 text-xs text-slate">
          {dateIn(flight.estimated_departure, flight.origin_tz)} · terminal{" "}
          {flight.origin_terminal || "—"} → {flight.destination_terminal || "—"}
          {late && (
            <span className="ml-2 text-signal-amber">
              {flight.delay_minutes} minutes late
            </span>
          )}
          {replaced && <span className="ml-2">· replaced</span>}
          {flight.is_replacement && (
            <span className="ml-2 text-signal-green">· your new flight</span>
          )}
        </p>
      </div>
    </div>
  );
}

export function ConnectionNote({
  airport,
  minutes,
  ok,
}: {
  airport: string;
  minutes: number;
  ok: boolean;
}) {
  return (
    <div className="mb-6 ml-7 flex items-center gap-2 rounded-lg border border-dashed border-rule px-3 py-2">
      <span className={`h-1.5 w-1.5 rounded-full ${ok ? "bg-signal-green" : "bg-signal-red"}`} />
      <p className="text-xs text-slate">
        {minutes >= 0 ? `${duration(minutes)} to connect at ${airport}` : `Connection at ${airport}`}
        {!ok && <span className="ml-1 font-medium text-signal-red">— too short to make</span>}
      </p>
    </div>
  );
}
