import { clock, duration, money, timeIn, titleise } from "../lib/format";
import type { Disruption, OfferRecord, Run, Step } from "../types";
import { Badge, Eyebrow, KeyValue, Strip } from "./primitives";

const STEP_TONE = {
  RUNNING: "accent",
  OK: "green",
  WARN: "amber",
  FAILED: "red",
  SKIPPED: "neutral",
} as const;

export function DisruptionAlert({
  disruption,
  explanation,
}: {
  disruption: Disruption;
  explanation?: string;
}) {
  const connection = disruption.detail?.connection;
  return (
    <div className="rounded-lg border-2 border-signal-red/30 bg-signal-redSoft p-5 shadow-strip">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <Eyebrow className="text-signal-red/70">
            Disruption detected · {clock(disruption.detected_at)} · {disruption.source}
          </Eyebrow>
          <h2 className="mt-1 font-display text-xl font-semibold text-signal-red">
            {disruption.headline}
          </h2>
        </div>
        <Badge tone="red">{titleise(disruption.type)}</Badge>
      </div>

      {explanation && <p className="mt-3 max-w-prose text-sm text-ink">{explanation}</p>}

      {connection && (
        <div className="mt-4 grid gap-3 sm:grid-cols-4">
          {[
            ["Available", duration(connection.available_minutes)],
            ["Required", duration(connection.required_minutes)],
            ["Shortfall", duration(connection.slack_minutes)],
            ["Verdict", connection.risk],
          ].map(([label, value]) => (
            <div key={label} className="rounded border border-signal-red/20 bg-white/70 px-3 py-2">
              <Eyebrow>{label}</Eyebrow>
              <p className="font-mono text-base tabular">{value}</p>
            </div>
          ))}
        </div>
      )}

      <p className="mt-3 font-mono text-[11px] text-signal-red/70">
        Event key {disruption.event_key}
      </p>
    </div>
  );
}

export function Timeline({ steps, state }: { steps: Step[]; state: string }) {
  if (!steps.length) {
    return (
      <p className="rounded-md border border-dashed border-rule px-4 py-8 text-center text-sm text-slate">
        Nothing has happened yet. Trigger a scenario from Demo controls.
      </p>
    );
  }
  const active = !["COMPLETED", "PARTIAL_SUCCESS", "FAILED", "FAILED_NO_OPTIONS"].includes(state);

  return (
    <ol className="relative space-y-2 pl-6">
      <span className="absolute left-[7px] top-2 bottom-2 w-px bg-rule" aria-hidden />
      {steps.map((step, index) => (
        <li key={step.id} className="relative">
          <span
            className={`absolute -left-[22px] top-4 h-3.5 w-3.5 rounded-full border-2 border-white
              ${step.status === "OK" ? "bg-signal-green" : ""}
              ${step.status === "WARN" ? "bg-signal-amber" : ""}
              ${step.status === "FAILED" ? "bg-signal-red" : ""}
              ${step.status === "SKIPPED" ? "bg-slate-muted" : ""}
              ${step.status === "RUNNING" ? "animate-pulsedot bg-accent" : ""}`}
            aria-hidden
          />
          <Strip
            tone={STEP_TONE[step.status] ?? "neutral"}
            slot={String(step.sequence).padStart(2, "0")}
            animate={index === steps.length - 1 && active}
          >
            <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
              <p className="font-display text-sm font-semibold">{step.title}</p>
              <span className="font-mono text-[11px] text-slate-muted tabular">
                {clock(step.started_at)}
                {step.ended_at && ` → ${clock(step.ended_at)}`}
              </span>
            </div>
            {step.message && <p className="mt-1 text-sm text-slate">{step.message}</p>}
            <StepDetail step={step} />
          </Strip>
        </li>
      ))}
    </ol>
  );
}

function StepDetail({ step }: { step: Step }) {
  const d = step.detail ?? {};
  const chips: string[] = [];
  if (d.count !== undefined) chips.push(`${d.count} itineraries`);
  if (d.valid !== undefined) chips.push(`${d.valid} valid`);
  if (d.rejected) chips.push(`${d.rejected} rejected`);
  if (d.price !== undefined) chips.push(money(d.price));
  if (d.provider_ref) chips.push(d.provider_ref);
  if (d.idempotency_key) chips.push(`key ${String(d.idempotency_key).slice(0, 28)}…`);
  if (d.idempotent_replay) chips.push("idempotent replay");
  if (!chips.length && !d.reasons) return null;

  return (
    <div className="mt-2 flex flex-wrap gap-1.5">
      {chips.map((chip) => (
        <span
          key={chip}
          className="rounded bg-strip px-2 py-0.5 font-mono text-[11px] text-slate tabular"
        >
          {chip}
        </span>
      ))}
      {d.reasons &&
        Object.entries(d.reasons as Record<string, number>).map(([code, count]) => (
          <span
            key={code}
            className="rounded border border-rule bg-white px-2 py-0.5 font-mono text-[11px] text-slate-muted"
          >
            {code} ×{count}
          </span>
        ))}
    </div>
  );
}

export function OfferStrip({
  record,
  selected,
  rank,
}: {
  record: OfferRecord;
  selected: boolean;
  rank?: number;
}) {
  const offer = record.offer;
  const breakdown = record.breakdown ?? {};
  const weights = breakdown.weights ?? {};
  const bars: [string, number][] = [
    ["cost", breakdown.cost ?? 0],
    ["arrival", breakdown.arrival ?? 0],
    ["stops", breakdown.stops ?? 0],
    ["airline", breakdown.airline ?? 0],
    ["risk", breakdown.connection_risk ?? 0],
  ];

  return (
    <Strip
      tone={selected ? "green" : record.valid ? "accent" : "neutral"}
      slot={rank ? `#${rank}` : undefined}
      className={record.valid ? "" : "opacity-75"}
    >
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
        <div>
          <Eyebrow>
            {offer.segments.map((s) => s.flight_number).join(" + ")} ·{" "}
            {offer.stops === 0 ? "non-stop" : `${offer.stops} stop`}
          </Eyebrow>
          <p className="font-mono text-base tabular">
            {timeIn(offer.departure)} → {timeIn(offer.arrival)}{" "}
            <span className="text-xs text-slate-muted">UTC</span>
          </p>
          <p className="mt-0.5 text-xs text-slate">
            {offer.origin} → {offer.destination} · {duration(offer.duration_minutes)} ·{" "}
            {offer.cabin.toLowerCase()} · {offer.seats_available} seat(s)
          </p>
        </div>
        <div className="text-right">
          <p className="font-mono text-lg tabular">{money(offer.price, offer.currency)}</p>
          {record.valid && (
            <p className="font-mono text-[11px] text-slate-muted tabular">
              score {record.score.toFixed(3)}
            </p>
          )}
          {selected && <Badge tone="green">Booked</Badge>}
        </div>
      </div>

      {offer.layovers.length > 0 && (
        <p className="mt-2 font-mono text-[11px] text-slate-muted">
          {offer.layovers
            .map((l) => `${l.airport} ${duration(l.minutes)}${l.overnight ? " overnight" : ""}`)
            .join(" · ")}
        </p>
      )}

      {record.valid ? (
        <div className="mt-3 space-y-1">
          {bars.map(([label, value]) => (
            <div key={label} className="flex items-center gap-2">
              <span className="w-14 font-mono text-[10px] uppercase text-slate-muted">{label}</span>
              <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-strip">
                <span
                  className="block h-full rounded-full bg-accent/60"
                  style={{ width: `${Math.round(value * 100)}%` }}
                />
              </span>
              <span className="w-16 text-right font-mono text-[10px] text-slate-muted tabular">
                {value.toFixed(2)} × {(weights[label === "risk" ? "connection_risk" : label] ?? 0).toFixed(2)}
              </span>
            </div>
          ))}
          {record.outcome !== "BOOKED" && record.outcome !== "VALID" && (
            <p className="pt-1 font-mono text-[11px] text-signal-amber">{titleise(record.outcome)}</p>
          )}
        </div>
      ) : (
        <ul className="mt-2 space-y-1">
          {record.rejections.map((r) => (
            <li key={r.code} className="flex items-baseline gap-2 text-xs">
              <span className="rounded bg-signal-redSoft px-1.5 py-0.5 font-mono text-[10px] text-signal-red">
                {r.code}
              </span>
              <span className="text-slate">{r.message}</span>
            </li>
          ))}
        </ul>
      )}
    </Strip>
  );
}

export function RecoveryConfirmation({ run }: { run: Run }) {
  const booking = run.bookings?.[0];
  const note = run.notifications?.[0];
  const selected = run.offers?.find((o) => o.offer_id === run.selected_offer_id);
  const offer = selected?.offer;

  return (
    <div className="rounded-lg border-2 border-signal-green/30 bg-signal-greenSoft p-5 shadow-strip">
      <Eyebrow className="text-signal-green/80">Recovery complete</Eyebrow>
      <h2 className="mt-1 font-display text-xl font-semibold text-signal-green">
        Traveller rebooked and notified
      </h2>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <div className="rounded border border-signal-green/20 bg-white px-4 py-3">
          <Eyebrow>New itinerary</Eyebrow>
          {offer ? (
            <>
              <p className="mt-1 font-mono text-base tabular">
                {offer.segments.map((s) => s.flight_number).join(" + ")}
              </p>
              <KeyValue k="Departs" v={`${timeIn(offer.departure)} UTC`} />
              <KeyValue k="Arrives" v={`${timeIn(offer.arrival)} UTC`} />
              <KeyValue k="Fare" v={money(offer.price, offer.currency)} />
            </>
          ) : (
            <p className="text-sm text-slate">Offer detail unavailable.</p>
          )}
          {booking && <KeyValue k="Booking reference" v={booking.provider_ref} />}
          <KeyValue k="Hotel updated" v={run.hotel_updated ? "yes" : "no"} />
        </div>

        <div className="rounded border border-signal-green/20 bg-white px-4 py-3">
          <Eyebrow>Message sent to the traveller</Eyebrow>
          {note ? (
            <>
              <p className="mt-1 font-display text-sm font-semibold">{note.subject}</p>
              <pre className="mt-2 max-h-52 overflow-auto whitespace-pre-wrap font-sans text-xs text-slate">
                {note.body}
              </pre>
              <p className="mt-2 font-mono text-[11px] text-slate-muted">
                {note.channel} → {note.recipient} · wording by {note.generated_by}
              </p>
            </>
          ) : (
            <p className="text-sm text-slate">No message recorded.</p>
          )}
        </div>
      </div>
    </div>
  );
}

export function PartialFailure({
  run,
  onRetry,
  retrying,
}: {
  run: Run;
  onRetry: () => void;
  retrying: boolean;
}) {
  const booking = run.bookings?.[0];
  return (
    <div className="rounded-lg border-2 border-signal-amber/40 bg-signal-amberSoft p-5 shadow-strip">
      <Eyebrow className="text-signal-amber/80">Partial success</Eyebrow>
      <h2 className="mt-1 font-display text-xl font-semibold text-signal-amber">
        Flight confirmed, hotel not updated
      </h2>
      <p className="mt-2 max-w-prose text-sm text-ink">{run.failure_reason}</p>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <div className="rounded border border-signal-amber/25 bg-white px-4 py-3">
          <Eyebrow>Done</Eyebrow>
          <KeyValue k="Flight rebooked" v={run.selected_offer_id ?? "-"} />
          {booking && <KeyValue k="Booking reference" v={booking.provider_ref} />}
          <KeyValue k="Traveller notified" v={run.notified ? "yes" : "no"} />
        </div>
        <div className="rounded border border-signal-amber/25 bg-white px-4 py-3">
          <Eyebrow>Still open</Eyebrow>
          <ul className="mt-1 space-y-2">
            {run.manual_actions.map((action) => (
              <li key={action.action} className="flex items-start gap-2 text-sm">
                <span
                  className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${
                    action.resolved ? "bg-signal-green" : "bg-signal-amber"
                  }`}
                />
                <span className={action.resolved ? "text-slate line-through" : "text-ink"}>
                  {action.action}
                </span>
              </li>
            ))}
          </ul>
          <button className="btn-primary mt-3" onClick={onRetry} disabled={retrying}>
            {retrying ? "Retrying hotel update" : "Retry hotel update"}
          </button>
        </div>
      </div>
    </div>
  );
}

export function EscalationNotice({ run }: { run: Run }) {
  return (
    <div className="rounded-lg border-2 border-signal-red/30 bg-signal-redSoft p-5 shadow-strip">
      <Eyebrow className="text-signal-red/80">Escalated to a human</Eyebrow>
      <h2 className="mt-1 font-display text-xl font-semibold text-signal-red">
        No alternative cleared the policy
      </h2>
      <p className="mt-2 max-w-prose text-sm text-ink">{run.failure_reason}</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Badge tone="red">{run.offers_seen} searched</Badge>
        <Badge tone="red">{run.offers_valid} valid</Badge>
        <Badge tone="red">{run.attempts} booking attempts</Badge>
      </div>
      <ul className="mt-4 space-y-1.5">
        {run.manual_actions.map((action) => (
          <li key={action.action} className="text-sm text-ink">
            • {action.action}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function ApprovalNotice({
  run,
  onApprove,
  approving,
}: {
  run: Run;
  onApprove: () => void;
  approving: boolean;
}) {
  const selected = run.offers?.find((o) => o.offer_id === run.selected_offer_id);
  return (
    <div className="rounded-lg border-2 border-signal-amber/40 bg-signal-amberSoft p-5 shadow-strip">
      <Eyebrow className="text-signal-amber/80">Held at the automation limit</Eyebrow>
      <h2 className="mt-1 font-display text-xl font-semibold text-signal-amber">
        Approval needed before booking
      </h2>
      <p className="mt-2 max-w-prose text-sm text-ink">
        The best remaining option costs more than the auto-rebooking ceiling in this trip's policy,
        so the engine stopped instead of spending the money.
      </p>
      {selected && (
        <p className="mt-3 font-mono text-sm tabular">
          {selected.offer.segments.map((s) => s.flight_number).join(" + ")} ·{" "}
          {money(selected.offer.price, selected.offer.currency)}
        </p>
      )}
      <button className="btn-primary mt-4" onClick={onApprove} disabled={approving}>
        {approving ? "Booking" : "Approve and book"}
      </button>
    </div>
  );
}
