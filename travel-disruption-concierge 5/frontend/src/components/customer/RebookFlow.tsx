import { duration, money, timeIn } from "../../lib/format";
import type { Disruption, OfferRecord, Policy, Run, Step, Trip } from "../../types";

/** Engine vocabulary translated into something a traveller would say. */
const PLAIN_STEP: Record<string, string> = {
  impact: "Checking what this affects",
  search: "Looking for other flights",
  filter: "Removing ones that break your rules",
  rank: "Putting the best options first",
  revalidate: "Confirming the price and seats",
  approval: "Waiting for approval",
  book: "Booking your seat",
  itinerary: "Updating your trip",
  hotel: "Telling your hotel you will be late",
  notify: "Sending your confirmation",
};

const PLAIN_REASON: Record<string, string> = {
  OVER_BUDGET: "Costs more than your limit",
  CABIN_TOO_LOW: "Lower cabin than you booked",
  AIRLINE_BLOCKED: "Airline you asked us to avoid",
  TOO_MANY_STOPS: "Too many stops",
  ARRIVES_TOO_LATE: "Arrives too late to be useful",
  NOT_REACHABLE: "Leaves before you could reach the gate",
  NO_SEATS: "No seats left",
  OVERNIGHT_LAYOVER: "Overnight layover",
  LAYOVER_TOO_TIGHT: "Layover too short to be safe",
  AIRPORT_CHANGE_NOT_ALLOWED: "Lands at a different airport",
  WRONG_DESTINATION: "Does not go where you are going",
};

export function DisruptionNotice({
  disruption,
  onRebook,
  starting,
  awaitingConsent,
}: {
  disruption: Disruption;
  onRebook: () => void;
  starting: boolean;
  awaitingConsent: boolean;
}) {
  const c = disruption.detail?.connection;

  return (
    <section className="animate-rise overflow-hidden rounded-2xl border border-signal-red/25 bg-linen shadow-pass">
      <div className="flex items-center gap-3 bg-signal-red px-6 py-3">
        <span className="h-2 w-2 animate-pulsedot rounded-full bg-white" />
        <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-white">
          Something has changed with your trip
        </p>
      </div>

      <div className="px-6 py-6 sm:px-8">
        <h2 className="font-display text-2xl font-bold tracking-tight sm:text-3xl">
          {disruption.type === "MISSED_CONNECTION"
            ? "You are not going to make your connection"
            : disruption.type === "CANCELLATION"
              ? "Your flight has been cancelled"
              : "Your flight is badly delayed"}
        </h2>

        <p className="mt-3 max-w-prose text-[15px] leading-relaxed text-slate">
          {disruption.headline}
        </p>

        {c && (
          <div className="mt-5 rounded-xl bg-sand px-5 py-4">
            <p className="text-sm text-ink">
              You would land with{" "}
              <span className="font-mono font-semibold tabular">
                {duration(c.available_minutes)}
              </span>{" "}
              to connect, and you need{" "}
              <span className="font-mono font-semibold tabular">
                {duration(c.required_minutes)}
              </span>{" "}
              to change terminals and clear the gate in time.
            </p>
            <p className="mt-2 font-mono text-sm tabular text-signal-red">
              Short by {duration(Math.abs(c.slack_minutes))}.
            </p>
          </div>
        )}

        {awaitingConsent ? (
          <div className="mt-6">
            <p className="mb-3 text-sm text-slate">
              We have not searched or booked anything yet. You can ask us to analyse the available
              alternatives, compare them against your rules and show you the best option.
            </p>
            <button className="btn-primary px-5 py-3 text-base" onClick={onRebook} disabled={starting}>
              {starting ? "Analysing your options…" : "Explore rebooking options"}
            </button>
            <p className="mt-2 font-mono text-[11px] text-slate-muted">
              Nothing is charged beyond your fare limit without asking you first.
            </p>
          </div>
        ) : (
          <p className="mt-6 text-sm text-slate">
            We are already sorting this out for you — no action needed.
          </p>
        )}
      </div>
    </section>
  );
}

export function RebookProgress({ run }: { run: Run }) {
  const steps = run.steps ?? [];
  const done = ["COMPLETED", "PARTIAL_SUCCESS", "FAILED", "FAILED_NO_OPTIONS"].includes(run.state);

  return (
    <section className="animate-rise rounded-2xl bg-linen px-6 py-6 shadow-pass sm:px-8">
      <div className="flex items-center justify-between gap-4">
        <h2 className="font-display text-xl font-semibold tracking-tight">
          {done ? "Here is what we did" : "Sorting out your trip"}
        </h2>
        {!done && (
          <span className="relative h-1 w-24 overflow-hidden rounded-full bg-sand">
            <span className="absolute inset-y-0 w-1/3 animate-sweep rounded-full bg-accent" />
          </span>
        )}
      </div>

      <ol className="mt-5 space-y-3">
        {steps.map((step: Step) => {
          const failed = step.status === "FAILED";
          const running = step.status === "RUNNING";
          return (
            <li key={step.id} className="flex items-start gap-3">
              <span
                className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold text-white
                  ${failed ? "bg-slate-muted" : running ? "animate-pulsedot bg-accent" : "bg-signal-green"}`}
              >
                {failed ? "×" : running ? "" : "✓"}
              </span>
              <div className="min-w-0">
                <p className={`text-sm ${failed ? "text-slate-muted" : "text-ink"}`}>
                  {PLAIN_STEP[step.key] ?? step.title}
                </p>
                {step.key === "search" && step.detail?.count ? (
                  <p className="font-mono text-xs text-slate-muted tabular">
                    {step.detail.count} flights considered
                  </p>
                ) : null}
                {step.key === "filter" && step.detail?.valid !== undefined ? (
                  <p className="font-mono text-xs text-slate-muted tabular">
                    {step.detail.valid} matched your rules
                  </p>
                ) : null}
                {failed && step.key === "revalidate" && (
                  <p className="text-xs text-slate-muted">
                    That fare had already gone — we moved to the next option.
                  </p>
                )}
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

export function NewFlightCard({ run, trip }: { run: Run; trip: Trip }) {
  const selected = run.offers?.find((o) => o.offer_id === run.selected_offer_id);
  const booking = run.bookings?.find((b) => b.status === "CONFIRMED");
  const offer = selected?.offer;

  // The offer payload is the richest source, but it is not the only one. If it
  // is missing for any reason, the rebooked legs on the itinerary itself carry
  // the same facts — so this panel still renders rather than vanishing.
  const replacements = trip.flights
    .filter((f) => f.is_replacement && f.status !== "REBOOKED")
    .sort((a, b) => a.sequence - b.sequence);

  const first = replacements[0];
  const last = replacements[replacements.length - 1];

  const origin = offer?.origin ?? first?.origin ?? "";
  const destination = offer?.destination ?? last?.destination ?? "";
  const departLabel = offer
    ? `${timeIn(offer.departure)} UTC`
    : first
      ? `${timeIn(first.estimated_departure, first.origin_tz)}`
      : "--:--";
  const arriveLabel = offer
    ? `${timeIn(offer.arrival)} UTC`
    : last
      ? `${timeIn(last.estimated_arrival, last.destination_tz)}`
      : "--:--";
  const flightNames = offer
    ? offer.segments.map((s) => `${s.carrier}${s.flight_number}`).join(" · ")
    : replacements.map((f) => f.label).join(" · ");
  const stops = offer ? offer.stops : Math.max(replacements.length - 1, 0);
  const fare = offer
    ? money(offer.price, offer.currency)
    : first
      ? money(first.fare_amount, first.currency)
      : "—";
  const cabin = (offer?.cabin ?? first?.cabin ?? "").replace("_", " ").toLowerCase();
  const reference = booking?.provider_ref ?? first?.pnr ?? "";

  // Nothing at all to show would mean the run reported success without leaving a
  // trace; say so plainly instead of rendering an empty space.
  if (!offer && !first) {
    return (
      <section className="animate-rise rounded-2xl border border-signal-amber/30 bg-linen px-6 py-6 shadow-pass sm:px-8">
        <h2 className="font-display text-xl font-semibold tracking-tight">
          Your rebooking is confirmed
        </h2>
        <p className="mt-2 text-sm text-slate">
          We could not load the new flight details just now. Your booking is safe — refresh in a
          moment, or check the confirmation we emailed you.
        </p>
      </section>
    );
  }

  return (
    <section className="animate-rise overflow-hidden rounded-2xl border border-signal-green/30 bg-linen shadow-pass">
      <div className="flex items-center gap-3 bg-signal-green px-6 py-3">
        <span className="h-2 w-2 rounded-full bg-white" />
        <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-white">
          You are rebooked
        </p>
      </div>

      <div className="px-6 py-6 sm:px-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="font-mono text-[11px] uppercase tracking-[0.16em] text-slate-muted">
              New flight
            </p>
            <p className="mt-1 font-display text-2xl font-bold tracking-tight">{flightNames}</p>
          </div>
          {reference && (
            <div className="text-right">
              <p className="font-mono text-[11px] uppercase tracking-[0.16em] text-slate-muted">
                Reference
              </p>
              <p className="mt-1 font-mono text-lg tabular">{reference}</p>
            </div>
          )}
        </div>

        <div className="mt-6 flex items-end gap-6">
          <div>
            <p className="font-display text-3xl font-bold leading-none">{origin}</p>
            <p className="mt-1.5 font-mono text-sm tabular text-slate">{departLabel}</p>
          </div>
          <div className="flex-1 pb-2">
            <span className="block h-px w-full bg-rule" />
            <p className="mt-1 text-center font-mono text-[10px] uppercase tracking-wider text-slate-muted">
              {stops === 0 ? "non-stop" : `${stops} stop`}
              {offer ? ` · ${duration(offer.duration_minutes)}` : ""}
            </p>
          </div>
          <div className="text-right">
            <p className="font-display text-3xl font-bold leading-none">{destination}</p>
            <p className="mt-1.5 font-mono text-sm tabular text-slate">{arriveLabel}</p>
          </div>
        </div>

        <div className="mt-6 flex flex-wrap gap-x-8 gap-y-3 border-t border-dashed border-rule pt-4">
          <Fact label="Fare" value={fare} />
          {cabin && <Fact label="Cabin" value={cabin} />}
          <Fact label="Hotel" value={run.hotel_updated ? "Told you will be late" : "Not updated"} />
        </div>

        {run.state === "PARTIAL_SUCCESS" && (
          <div className="mt-5 rounded-xl border border-signal-amber/30 bg-signal-amberSoft px-4 py-3">
            <p className="text-sm text-ink">
              Your flight is confirmed. We could not reach your hotel automatically, so someone from
              our team is calling them — you do not need to do anything.
            </p>
          </div>
        )}
      </div>
    </section>
  );
}

export function RebookingChoiceCards({
  options,
  policy,
  bookingOfferId,
  onBook,
}: {
  options: OfferRecord[];
  policy: Policy;
  bookingOfferId: string;
  onBook: (offerId: string) => void;
}) {
  if (!options.length) return null;

  const lowestPrice = Math.min(...options.map((item) => item.offer.price));
  const earliestArrival = Math.min(
    ...options.map((item) => new Date(item.offer.arrival).getTime()),
  );
  const fewestStops = Math.min(...options.map((item) => item.offer.stops));
  const shortestJourney = Math.min(...options.map((item) => item.offer.duration_minutes));

  return (
    <section>
      <div className="mb-5">
        <p className="font-mono text-[11px] uppercase tracking-[0.16em] text-accent">
          Your decision
        </p>
        <h2 className="mt-1 font-display text-2xl font-semibold">
          Choose one of your top three options
        </h2>
        <p className="mt-2 max-w-3xl text-sm text-slate">
          Every option below passes your hard travel rules. We compared cost, arrival time, stops,
          airline preference and connection risk. Nothing is booked until you choose.
        </p>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        {options.map((record) => {
          const offer = record.offer;
          const advice = record.breakdown?.agent_advice;
          const recommended = Boolean(record.breakdown?.agent_recommended);
          const bestFor = [
            offer.price === lowestPrice ? "Lowest price" : "",
            new Date(offer.arrival).getTime() === earliestArrival ? "Earliest arrival" : "",
            offer.stops === fewestStops ? "Fewest stops" : "",
            offer.duration_minutes === shortestJourney ? "Shortest journey" : "",
          ].filter(Boolean);
          const preferred = offer.carriers.every((carrier) =>
            policy.preferred_airlines.includes(carrier),
          );

          return (
            <article
              key={record.offer_id}
              className={`relative flex flex-col overflow-hidden rounded-2xl border bg-linen shadow-pass ${
                recommended ? "border-accent ring-2 ring-accent/10" : "border-rule"
              }`}
            >
              {recommended && (
                <div className="bg-accent px-4 py-2 text-center font-mono text-[10px] uppercase tracking-[0.18em] text-white">
                  Recommended
                </div>
              )}
              <div className="flex flex-1 flex-col px-5 py-5">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="font-mono text-[10px] uppercase tracking-wider text-slate-muted">
                      Option {record.rank}
                    </p>
                    <h3 className="mt-1 font-display text-lg font-semibold">
                      {offer.segments.map((segment) => segment.flight_number).join(" + ")}
                    </h3>
                  </div>
                  <p className="font-mono text-base font-semibold tabular">
                    {money(offer.price, offer.currency)}
                  </p>
                </div>

                <div className="mt-4 grid grid-cols-2 gap-3 rounded-xl bg-sand px-4 py-3">
                  <Fact label="Departs" value={`${timeIn(offer.departure)} UTC`} />
                  <Fact label="Arrives" value={`${timeIn(offer.arrival)} UTC`} />
                  <Fact
                    label="Journey"
                    value={`${duration(offer.duration_minutes)} · ${
                      offer.stops === 0 ? "non-stop" : `${offer.stops} stop`
                    }`}
                  />
                  <Fact label="Cabin" value={offer.cabin.replace("_", " ").toLowerCase()} />
                </div>

                {bestFor.length > 0 && (
                  <div className="mt-4 flex flex-wrap gap-1.5">
                    {bestFor.map((label) => (
                      <span
                        key={label}
                        className="rounded-full bg-signal-greenSoft px-2.5 py-1 text-[10px] font-semibold text-signal-green"
                      >
                        {label}
                      </span>
                    ))}
                  </div>
                )}

                <div className="mt-5">
                  <p className="font-display text-sm font-semibold">Why it fits your rules</p>
                  <ul className="mt-2 space-y-1.5 text-xs leading-relaxed text-slate">
                    <li>✓ Fare is within your {money(policy.max_price, policy.currency)} limit.</li>
                    <li>
                      ✓ {offer.stops === 0 ? "Non-stop" : `${offer.stops} stop`} is within your{" "}
                      {policy.max_stops}-stop maximum.
                    </li>
                    <li>✓ {offer.cabin.replace("_", " ").toLowerCase()} meets your cabin rule.</li>
                    <li>
                      ✓ {preferred ? "Uses your preferred airline list." : "Uses an allowed airline."}
                    </li>
                    <li>
                      ✓ Arrives {record.breakdown?.arrival_delay_minutes ?? 0} minutes after the
                      original plan, within your limit.
                    </li>
                  </ul>
                </div>

                {(advice?.advantages?.length || advice?.tradeoffs?.length) && (
                  <div className="mt-5 border-t border-rule pt-4">
                    <p className="font-display text-sm font-semibold">How this option compares</p>
                    <ul className="mt-2 space-y-1.5 text-xs leading-relaxed text-slate">
                      {(advice?.advantages ?? []).slice(0, 2).map((point: string) => (
                        <li key={point}>+ {point}</li>
                      ))}
                      {(advice?.tradeoffs ?? []).slice(0, 2).map((point: string) => (
                        <li key={point}>• {point}</li>
                      ))}
                    </ul>
                  </div>
                )}

                <button
                  type="button"
                  className={`${recommended ? "btn-primary" : "btn-ghost"} mt-5 w-full`}
                  onClick={() => onBook(record.offer_id)}
                  disabled={Boolean(bookingOfferId)}
                >
                  {bookingOfferId === record.offer_id ? "Booking this option…" : "Book this option"}
                </button>
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-slate-muted">{label}</p>
      <p className="mt-0.5 text-sm font-medium">{value}</p>
    </div>
  );
}

/**
 * The options that were considered and dropped. Kept traveller-facing on purpose:
 * seeing what was ruled out, and why, is what makes the choice trustworthy.
 */
export function RuledOut({
  rejected,
  alternatives,
  selectedId,
}: {
  rejected: OfferRecord[];
  alternatives: OfferRecord[];
  selectedId: string | null;
}) {
  if (!rejected.length && !alternatives.length) return null;

  return (
    <section className="rounded-2xl bg-linen px-6 py-6 shadow-pass sm:px-8">
      <h2 className="font-display text-xl font-semibold tracking-tight">
        Why this flight and not another
      </h2>
      <p className="mt-1 text-sm text-slate">
        We looked at every option out of your connecting airport. Here is the whole shortlist.
      </p>

      {alternatives.length > 0 && (
        <>
          <p className="mt-6 font-mono text-[11px] uppercase tracking-[0.16em] text-slate-muted">
            Also possible
          </p>
          <ul className="mt-2 divide-y divide-rule/70">
            {alternatives.map((record) => (
              <li key={record.id} className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 py-3">
                <span className="font-mono text-sm tabular">
                  {record.offer.segments.map((s) => s.flight_number).join(" + ")}
                  {record.offer_id === selectedId && (
                    <span className="ml-2 rounded bg-signal-greenSoft px-1.5 py-0.5 text-[10px] uppercase text-signal-green">
                      chosen
                    </span>
                  )}
                </span>
                <span className="text-xs text-slate">
                  arrives {timeIn(record.offer.arrival)} UTC ·{" "}
                  {record.offer.stops === 0 ? "non-stop" : `${record.offer.stops} stop`}
                </span>
                <span className="font-mono text-sm tabular">
                  {money(record.offer.price, record.offer.currency)}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}

      {rejected.length > 0 && (
        <>
          <p className="mt-7 font-mono text-[11px] uppercase tracking-[0.16em] text-slate-muted">
            Ruled out ({rejected.length})
          </p>
          <ul className="mt-2 divide-y divide-rule/70">
            {rejected.map((record) => (
              <li
                key={record.id}
                className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 py-3 opacity-70"
              >
                <span className="font-mono text-sm tabular line-through decoration-slate-muted/60">
                  {record.offer.segments.map((s) => s.flight_number).join(" + ")}
                </span>
                <span className="text-xs text-slate">
                  {record.rejections
                    .map((r) => PLAIN_REASON[r.code] ?? r.message)
                    .join(" · ")}
                </span>
                <span className="font-mono text-sm tabular text-slate-muted">
                  {money(record.offer.price, record.offer.currency)}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

export function EscalationCard({ run }: { run: Run }) {
  return (
    <section className="animate-rise overflow-hidden rounded-2xl border border-signal-amber/30 bg-linen shadow-pass">
      <div className="bg-signal-amber px-6 py-3">
        <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-white">
          A person is taking this over
        </p>
      </div>
      <div className="px-6 py-6 sm:px-8">
        <h2 className="font-display text-xl font-semibold tracking-tight">
          Nothing available matched your rules
        </h2>
        <p className="mt-2 max-w-prose text-sm text-slate">
          We checked {run.offers_seen} alternatives and none of them worked within the limits you
          set. One of our team has been alerted and will call you shortly.
        </p>
      </div>
    </section>
  );
}
