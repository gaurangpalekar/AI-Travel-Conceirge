import type { ReactNode } from "react";

type Tone = "neutral" | "accent" | "red" | "amber" | "green";

const EDGE: Record<Tone, string> = {
  neutral: "bg-slate-muted",
  accent: "bg-accent",
  red: "bg-signal-red",
  amber: "bg-signal-amber",
  green: "bg-signal-green",
};

const CHIP: Record<Tone, string> = {
  neutral: "bg-strip text-slate border-rule",
  accent: "bg-accent-soft text-accent border-accent/25",
  red: "bg-signal-redSoft text-signal-red border-signal-red/25",
  amber: "bg-signal-amberSoft text-signal-amber border-signal-amber/25",
  green: "bg-signal-greenSoft text-signal-green border-signal-green/25",
};

/**
 * The signature element: a control-tower flight progress strip. A coloured edge
 * carries status, the slot number carries order, everything else is data.
 */
export function Strip({
  tone = "neutral",
  slot,
  children,
  className = "",
  animate = false,
  onClick,
}: {
  tone?: Tone;
  slot?: string;
  children: ReactNode;
  className?: string;
  animate?: boolean;
  onClick?: () => void;
}) {
  const shell = `relative flex w-full overflow-hidden rounded-md border border-rule bg-white text-left shadow-strip
    ${onClick ? "transition-shadow hover:shadow-lift" : ""} ${animate ? "animate-slidein" : ""} ${className}`;

  const inner = (
    <>
      <span className={`w-1.5 shrink-0 ${EDGE[tone]}`} aria-hidden />
      {slot && (
        <span className="flex w-9 shrink-0 items-center justify-center border-r border-rule bg-strip font-mono text-[11px] text-slate-muted">
          {slot}
        </span>
      )}
      <div className="min-w-0 flex-1 px-4 py-3">{children}</div>
    </>
  );

  if (onClick) {
    return (
      <button type="button" onClick={onClick} className={shell}>
        {inner}
      </button>
    );
  }
  return <div className={shell}>{inner}</div>;
}

export function Badge({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 font-mono text-[11px] uppercase tracking-wider ${CHIP[tone]}`}
    >
      {children}
    </span>
  );
}

export function Eyebrow({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <p className={`eyebrow ${className}`}>{children}</p>;
}

export function Section({
  title,
  eyebrow,
  action,
  children,
  className = "",
}: {
  title: string;
  eyebrow?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={className}>
      <header className="mb-3 flex items-end justify-between gap-4">
        <div>
          {eyebrow && <Eyebrow>{eyebrow}</Eyebrow>}
          <h2 className="font-display text-lg font-semibold tracking-tight">{title}</h2>
        </div>
        {action}
      </header>
      {children}
    </section>
  );
}

export function MetricTile({
  label,
  value,
  hint,
  tone = "neutral",
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  tone?: Tone;
}) {
  const colour =
    tone === "green"
      ? "text-signal-green"
      : tone === "red"
        ? "text-signal-red"
        : tone === "amber"
          ? "text-signal-amber"
          : "text-ink";
  return (
    <div className="card px-4 py-3">
      <Eyebrow>{label}</Eyebrow>
      <p className={`mt-1 font-mono text-2xl tabular ${colour}`}>{value}</p>
      {hint && <p className="mt-0.5 text-xs text-slate">{hint}</p>}
    </div>
  );
}

export function KeyValue({ k, v, mono = true }: { k: string; v: ReactNode; mono?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-rule/60 py-1.5 last:border-0">
      <span className="text-xs text-slate">{k}</span>
      <span className={`text-sm ${mono ? "font-mono tabular" : ""}`}>{v}</span>
    </div>
  );
}

export function Empty({ title, body, action }: { title: string; body: string; action?: ReactNode }) {
  return (
    <div className="card flex flex-col items-start gap-3 px-5 py-8">
      <div>
        <p className="font-display text-base font-semibold">{title}</p>
        <p className="mt-1 max-w-prose text-sm text-slate">{body}</p>
      </div>
      {action}
    </div>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 px-1 py-6 font-mono text-xs uppercase tracking-widest text-slate-muted">
      <span className="h-1.5 w-1.5 animate-pulsedot rounded-full bg-accent" />
      {label}
    </div>
  );
}

export function ErrorNote({ message }: { message: string }) {
  return (
    <div className="rounded-md border border-signal-red/30 bg-signal-redSoft px-4 py-3">
      <p className="font-display text-sm font-semibold text-signal-red">Something went wrong</p>
      <p className="mt-1 font-mono text-xs text-signal-red">{message}</p>
    </div>
  );
}

export const runTone = (state: string): Tone => {
  if (state === "COMPLETED") return "green";
  if (state === "PARTIAL_SUCCESS" || state === "AWAITING_APPROVAL") return "amber";
  if (state === "FAILED" || state === "FAILED_NO_OPTIONS") return "red";
  return "accent";
};

export const statusTone = (status: string): Tone => {
  switch (status) {
    case "ON_TRACK":
    case "RECOVERED":
    case "LANDED":
    case "CONFIRMED":
    case "SCHEDULED":
      return "green";
    case "AT_RISK":
    case "DELAYED":
    case "MODIFIED":
      return "amber";
    case "DISRUPTED":
    case "CANCELLED":
    case "MISSED":
    case "NEEDS_ATTENTION":
    case "UPDATE_FAILED":
      return "red";
    default:
      return "neutral";
  }
};
