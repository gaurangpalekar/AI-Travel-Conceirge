import { dateIn, duration, money, signed, timeIn } from "../lib/format";
import type { Connection, Flight, Hotel } from "../types";
import { Badge, Eyebrow, Strip, statusTone } from "./primitives";

export function FlightStrip({ flight, index }: { flight: Flight; index: number }) {
  const late = flight.delay_minutes > 0;
  const tone =
    flight.status === "CANCELLED" || flight.status === "MISSED"
      ? "red"
      : flight.status === "REBOOKED"
        ? "neutral"
        : late
          ? "amber"
          : flight.is_replacement
            ? "green"
            : "accent";

  return (
    <Strip tone={tone} slot={String(index).padStart(2, "0")} className={flight.status === "REBOOKED" ? "opacity-60" : ""}>
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
        <div className="min-w-[10rem]">
          <Eyebrow>
            {flight.is_replacement ? "Replacement leg" : "Original leg"} · {flight.cabin}
          </Eyebrow>
          <p className="font-mono text-base font-medium tabular">{flight.label}</p>
          <p className="mt-0.5 text-xs text-slate">
            {flight.origin}
            {flight.origin_terminal && ` ${flight.origin_terminal}`} → {flight.destination}
            {flight.destination_terminal && ` ${flight.destination_terminal}`}
          </p>
        </div>

        <div className="flex items-baseline gap-6">
          <TimeBlock
            label="Departs"
            time={timeIn(flight.estimated_departure, flight.origin_tz)}
            date={dateIn(flight.estimated_departure, flight.origin_tz)}
            struck={late ? timeIn(flight.scheduled_departure, flight.origin_tz) : undefined}
          />
          <TimeBlock
            label="Arrives"
            time={timeIn(flight.estimated_arrival, flight.destination_tz)}
            date={dateIn(flight.estimated_arrival, flight.destination_tz)}
            struck={late ? timeIn(flight.scheduled_arrival, flight.destination_tz) : undefined}
          />
        </div>

        <div className="flex flex-col items-end gap-1.5">
          <Badge tone={statusTone(flight.status)}>{flight.status}</Badge>
          <span className="font-mono text-[11px] text-slate-muted tabular">
            {late ? `${signed(flight.delay_minutes)} min` : "on time"}
            {flight.pnr && ` · ${flight.pnr}`}
          </span>
          {flight.fare_amount > 0 && (
            <span className="font-mono text-[11px] text-slate-muted tabular">
              {money(flight.fare_amount, flight.currency)}
            </span>
          )}
        </div>
      </div>
    </Strip>
  );
}

function TimeBlock({
  label,
  time,
  date,
  struck,
}: {
  label: string;
  time: string;
  date: string;
  struck?: string;
}) {
  return (
    <div>
      <Eyebrow>{label}</Eyebrow>
      <p className="font-mono text-xl tabular">
        {struck && <s className="mr-2 text-sm text-slate-muted">{struck}</s>}
        {time}
      </p>
      <p className="font-mono text-[11px] text-slate-muted">{date}</p>
    </div>
  );
}

/** The arithmetic behind the verdict, shown in full so it can be checked. */
export function ConnectionPanel({ connection }: { connection: Connection }) {
  const tone = connection.risk === "MISSED" ? "red" : connection.risk === "TIGHT" ? "amber" : "green";
  const verdict =
    connection.risk === "MISSED"
      ? `Missed by ${Math.abs(connection.slack_minutes)} min`
      : `${connection.slack_minutes} min of slack`;

  const rows = [
    ["Ground time available", duration(connection.available_minutes)],
    ["Minimum connection time", duration(connection.minimum_connection_minutes)],
    [
      connection.airport_change ? "Airport change" : "Terminal transfer",
      duration(connection.terminal_transfer_minutes),
    ],
    ["Safety buffer", duration(connection.safety_buffer_minutes)],
  ];

  return (
    <Strip tone={tone}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Eyebrow>Connection at {connection.airport}</Eyebrow>
          <p className="font-mono text-sm tabular">
            {connection.inbound} → {connection.outbound}
          </p>
        </div>
        <Badge tone={tone}>
          {connection.risk} · {verdict}
        </Badge>
      </div>

      <dl className="mt-3 grid gap-x-8 gap-y-1 sm:grid-cols-2">
        {rows.map(([label, value]) => (
          <div key={label} className="flex items-baseline justify-between border-b border-rule/60 py-1">
            <dt className="text-xs text-slate">{label}</dt>
            <dd className="font-mono text-sm tabular">{value}</dd>
          </div>
        ))}
      </dl>

      <p className="mt-3 rounded bg-strip px-3 py-2 font-mono text-xs tabular text-slate">
        {connection.available_minutes} available − ({connection.minimum_connection_minutes} +{" "}
        {connection.terminal_transfer_minutes} + {connection.safety_buffer_minutes} required) ={" "}
        <span className={connection.feasible ? "text-signal-green" : "text-signal-red"}>
          {signed(connection.slack_minutes)} min
        </span>
      </p>
    </Strip>
  );
}

export function HotelStrip({ hotel }: { hotel: Hotel }) {
  const tone =
    hotel.status === "UPDATE_FAILED" ? "red" : hotel.status === "MODIFIED" ? "amber" : "green";
  return (
    <Strip tone={tone}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Eyebrow>Hotel · {hotel.provider_ref}</Eyebrow>
          <p className="font-display text-sm font-semibold">{hotel.hotel_name}</p>
          <p className="text-xs text-slate">{hotel.city}</p>
        </div>
        <div className="flex items-baseline gap-6">
          <div>
            <Eyebrow>Check in</Eyebrow>
            <p className="font-mono text-sm tabular">{hotel.check_in}</p>
          </div>
          <div>
            <Eyebrow>Arrival held for</Eyebrow>
            <p className="font-mono text-sm tabular">
              {timeIn(hotel.expected_arrival, "UTC")} UTC
            </p>
          </div>
        </div>
        <Badge tone={tone}>{hotel.status}</Badge>
      </div>
      {hotel.last_note && (
        <p className="mt-2 rounded bg-strip px-3 py-2 text-xs text-slate">{hotel.last_note}</p>
      )}
    </Strip>
  );
}
