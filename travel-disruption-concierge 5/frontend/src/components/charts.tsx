import { Eyebrow } from "./primitives";

/** Paired daily bars: demand against what was resolved automatically. */
export function DailyBars({
  series,
  height = 132,
}: {
  series: { date: string; disruptions: number; recovered: number }[];
  height?: number;
}) {
  const max = Math.max(1, ...series.map((d) => d.disruptions));
  const slot = 100 / Math.max(series.length, 1);
  const barW = slot * 0.34;

  return (
    <figure>
      <svg
        viewBox={`0 0 100 ${height}`}
        preserveAspectRatio="none"
        className="w-full"
        style={{ height }}
        role="img"
        aria-label="Disruptions detected and recoveries completed per day"
      >
        {[0.25, 0.5, 0.75, 1].map((f) => (
          <line
            key={f}
            x1="0"
            x2="100"
            y1={height - f * (height - 18)}
            y2={height - f * (height - 18)}
            stroke="#D3DAE4"
            strokeWidth="0.5"
            vectorEffect="non-scaling-stroke"
          />
        ))}
        {series.map((d, i) => {
          const x = i * slot;
          const hD = (d.disruptions / max) * (height - 18);
          const hR = (d.recovered / max) * (height - 18);
          return (
            <g key={d.date}>
              <rect
                x={x + slot * 0.12}
                y={height - 18 - hD}
                width={barW}
                height={Math.max(hD, d.disruptions ? 1.5 : 0)}
                fill="#C0392B"
                opacity="0.75"
              />
              <rect
                x={x + slot * 0.12 + barW + slot * 0.06}
                y={height - 18 - hR}
                width={barW}
                height={Math.max(hR, d.recovered ? 1.5 : 0)}
                fill="#17795E"
                opacity="0.85"
              />
            </g>
          );
        })}
      </svg>
      <div className="mt-1 flex justify-between font-mono text-[10px] text-slate-muted">
        <span>{series[0]?.date.slice(5)}</span>
        <span>{series[series.length - 1]?.date.slice(5)}</span>
      </div>
      <figcaption className="mt-2 flex gap-4 font-mono text-[10px] uppercase tracking-wider text-slate-muted">
        <span className="flex items-center gap-1.5">
          <span className="h-2 w-2 bg-signal-red/75" /> detected
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-2 w-2 bg-signal-green/85" /> recovered
        </span>
      </figcaption>
    </figure>
  );
}

/** Outcome split. A ring rather than a pie: the hole carries the headline number. */
export function Donut({
  segments,
  centreValue,
  centreLabel,
}: {
  segments: { label: string; value: number; colour: string }[];
  centreValue: string;
  centreLabel: string;
}) {
  const total = segments.reduce((sum, s) => sum + s.value, 0) || 1;
  const R = 42;
  const C = 2 * Math.PI * R;
  let offset = 0;

  return (
    <div className="flex items-center gap-6">
      <svg viewBox="0 0 110 110" className="h-32 w-32 shrink-0 -rotate-90" role="img" aria-label={centreLabel}>
        <circle cx="55" cy="55" r={R} fill="none" stroke="#E7EBF0" strokeWidth="14" />
        {segments.map((s) => {
          const length = (s.value / total) * C;
          const dash = `${length} ${C - length}`;
          const el = (
            <circle
              key={s.label}
              cx="55"
              cy="55"
              r={R}
              fill="none"
              stroke={s.colour}
              strokeWidth="14"
              strokeDasharray={dash}
              strokeDashoffset={-offset}
            />
          );
          offset += length;
          return el;
        })}
      </svg>

      <div className="min-w-0">
        <p className="font-mono text-3xl tabular">{centreValue}</p>
        <p className="text-xs text-slate">{centreLabel}</p>
        <ul className="mt-3 space-y-1">
          {segments.map((s) => (
            <li key={s.label} className="flex items-center gap-2 text-xs">
              <span className="h-2 w-2 shrink-0 rounded-sm" style={{ background: s.colour }} />
              <span className="text-slate">{s.label}</span>
              <span className="ml-auto font-mono tabular">{s.value}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

/** Ranked horizontal bars — used for rejection reasons. */
export function RankedBars({
  data,
  colour = "#2B4ACB",
}: {
  data: Record<string, number>;
  colour?: string;
}) {
  const entries = Object.entries(data).sort((a, b) => b[1] - a[1]);
  if (!entries.length) {
    return <p className="py-4 text-sm text-slate">Nothing recorded yet.</p>;
  }
  const max = Math.max(...entries.map(([, v]) => v));

  return (
    <ul className="space-y-2">
      {entries.map(([label, value]) => (
        <li key={label} className="flex items-center gap-3">
          <span className="w-52 shrink-0 truncate font-mono text-[11px] text-slate">{label}</span>
          <span className="h-2.5 flex-1 overflow-hidden rounded-full bg-strip">
            <span
              className="block h-full rounded-full"
              style={{ width: `${(value / max) * 100}%`, background: colour, opacity: 0.7 }}
            />
          </span>
          <span className="w-8 text-right font-mono text-xs tabular">{value}</span>
        </li>
      ))}
    </ul>
  );
}

/** Big single number with supporting context. */
export function StatBig({
  label,
  value,
  unit,
  hint,
  tone = "ink",
}: {
  label: string;
  value: string | number;
  unit?: string;
  hint?: string;
  tone?: "ink" | "green" | "amber" | "red" | "accent";
}) {
  const colour = {
    ink: "text-ink",
    green: "text-signal-green",
    amber: "text-signal-amber",
    red: "text-signal-red",
    accent: "text-accent",
  }[tone];

  return (
    <div className="card px-5 py-4">
      <Eyebrow>{label}</Eyebrow>
      <p className={`mt-1.5 font-mono text-3xl tabular ${colour}`}>
        {value}
        {unit && <span className="ml-1 text-lg text-slate-muted">{unit}</span>}
      </p>
      {hint && <p className="mt-1 text-xs leading-relaxed text-slate">{hint}</p>}
    </div>
  );
}

/** A single proportion, shown as a track. */
export function Gauge({ pct, label, hint }: { pct: number; label: string; hint?: string }) {
  const clamped = Math.max(0, Math.min(100, pct));
  return (
    <div className="card px-5 py-4">
      <Eyebrow>{label}</Eyebrow>
      <p className="mt-1.5 font-mono text-3xl tabular text-signal-green">
        {clamped}
        <span className="ml-0.5 text-lg text-slate-muted">%</span>
      </p>
      <span className="mt-3 block h-2 overflow-hidden rounded-full bg-strip">
        <span
          className="block h-full rounded-full bg-signal-green/75"
          style={{ width: `${clamped}%` }}
        />
      </span>
      {hint && <p className="mt-2 text-xs leading-relaxed text-slate">{hint}</p>}
    </div>
  );
}
