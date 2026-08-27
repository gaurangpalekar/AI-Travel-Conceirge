import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { api } from "../../lib/api";
import { money } from "../../lib/format";
import type { Policy } from "../../types";

const CABINS = [
  ["ECONOMY", "Economy"],
  ["PREMIUM_ECONOMY", "Premium economy"],
  ["BUSINESS", "Business"],
  ["FIRST", "First"],
];

export default function MyRules() {
  const { code = "" } = useParams();
  const [saved, setSaved] = useState<Policy | null>(null);
  const [draft, setDraft] = useState<Policy | null>(null);
  const [busy, setBusy] = useState(false);
  const [justSaved, setJustSaved] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api
      .policy(code)
      .then((p) => {
        setSaved(p);
        setDraft(p);
        setError("");
      })
      .catch((e: Error) => setError(e.message));
  }, [code]);

  useEffect(load, [load]);

  if (error) {
    return (
      <div className="mx-auto max-w-3xl rounded-2xl border border-signal-red/25 bg-signal-redSoft px-6 py-5">
        <p className="font-display text-sm font-semibold text-signal-red">
          We cannot load your rules
        </p>
        <p className="mt-1 font-mono text-xs text-signal-red">{error}</p>
      </div>
    );
  }

  if (!saved || !draft) {
    return <div className="mx-auto h-64 max-w-3xl animate-pulsedot rounded-2xl bg-linen shadow-pass" />;
  }

  const set = <K extends keyof Policy>(key: K, value: Policy[K]) => {
    setDraft({ ...draft, [key]: value });
    setJustSaved(false);
  };

  const dirty = JSON.stringify(saved) !== JSON.stringify(draft);

  const save = async () => {
    setBusy(true);
    try {
      const updated = await api.savePolicy(code, draft);
      setSaved(updated);
      setDraft(updated);
      setJustSaved(true);
      setError("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <Link
        to={`/trip/${code}`}
        className="inline-block font-mono text-[11px] uppercase tracking-[0.18em] text-slate-muted hover:text-accent"
      >
        ← Back to trip
      </Link>

      <header>
        <h1 className="font-display text-3xl font-bold tracking-tight sm:text-4xl">Your rules</h1>
        <p className="mt-2 max-w-prose text-[15px] leading-relaxed text-slate">
          These decide what we book for you when something goes wrong. We apply them before we spend
          anything, and we show you every option they ruled out.
        </p>
      </header>

      <Card
        title="When something breaks"
        blurb="How much freedom you want us to have."
      >
        <Switch
          label="Ask me before booking anything"
          hint="We will find your options and wait for you to choose. Turn this off and we will simply sort it out."
          checked={draft.require_traveller_consent}
          onChange={(v) => set("require_traveller_consent", v)}
        />
        <Switch
          label="Update my hotel automatically"
          hint="We tell the hotel to expect you later so your room is held."
          checked={draft.auto_hotel_update_enabled}
          onChange={(v) => set("auto_hotel_update_enabled", v)}
        />
      </Card>

      <Card title="Money" blurb="We will never go past these figures without asking you.">
        <Money
          label="The most you would ever pay"
          value={draft.max_price}
          currency={draft.currency}
          onChange={(v) => set("max_price", v)}
        />
        <Money
          label="Book without checking, up to"
          hint="Anything dearer than this stops and waits for you, even when automatic rebooking is on."
          value={draft.auto_rebook_max_price}
          currency={draft.currency}
          onChange={(v) => set("auto_rebook_max_price", v)}
        />
      </Card>

      <Card title="How you like to fly" blurb="We rule out anything that does not match.">
        <Choice
          label="Never put me in a cabin below"
          value={draft.min_cabin}
          options={CABINS}
          onChange={(v) => set("min_cabin", v)}
        />
        <Choice
          label="Most stops you will accept"
          value={String(draft.max_stops)}
          options={[
            ["0", "Non-stop only"],
            ["1", "One stop"],
            ["2", "Two stops"],
          ]}
          onChange={(v) => set("max_stops", Number(v))}
        />
        <Text
          label="Airlines you prefer"
          hint="Two-letter codes, separated by commas. We favour these when scoring."
          value={draft.preferred_airlines.join(", ")}
          onChange={(v) => set("preferred_airlines", splitCodes(v))}
        />
        <Text
          label="Airlines to avoid"
          hint="We will not book these at all."
          value={draft.blocked_airlines.join(", ")}
          onChange={(v) => set("blocked_airlines", splitCodes(v))}
        />
        <Switch
          label="Overnight layovers are fine"
          hint="A long wait through the night between flights."
          checked={draft.allow_overnight_layover}
          onChange={(v) => set("allow_overnight_layover", v)}
        />
        <Switch
          label="I can change airports"
          hint="For example landing at Gatwick when you were booked to Heathrow."
          checked={draft.allow_airport_change}
          onChange={(v) => set("allow_airport_change", v)}
        />
      </Card>

      <Card
        title="Connections"
        blurb="How much time you want on the ground before we call a connection safe."
      >
        <Stepper
          label="Least time between flights"
          unit="minutes"
          value={draft.minimum_connection_minutes}
          onChange={(v) => set("minimum_connection_minutes", v)}
        />
        <Stepper
          label="Extra breathing room"
          unit="minutes"
          hint="Added on top of the walk between terminals. Higher means we call a connection risky sooner."
          value={draft.safety_buffer_minutes}
          onChange={(v) => set("safety_buffer_minutes", v)}
        />
        <Stepper
          label="Latest you would accept arriving"
          unit="minutes later than planned"
          value={draft.max_arrival_delay_minutes}
          onChange={(v) => set("max_arrival_delay_minutes", v)}
        />
      </Card>

      <Card
        title="What matters most to you"
        blurb="When several flights all fit your rules, we use this to pick between them."
      >
        {(
          [
            ["weight_cost", "Keeping the cost down"],
            ["weight_arrival", "Getting there soonest"],
            ["weight_stops", "Fewest stops"],
            ["weight_airline", "Flying an airline you like"],
            ["weight_risk", "A comfortable connection"],
          ] as [keyof Policy, string][]
        ).map(([key, label]) => (
          <div key={key} className="border-b border-rule/60 py-3 last:border-0">
            <div className="flex items-baseline justify-between gap-4">
              <span className="text-sm">{label}</span>
              <span className="font-mono text-xs text-slate-muted tabular">
                {Math.round((draft[key] as number) * 100)}%
              </span>
            </div>
            <input
              className="mt-2 w-full accent-[#2B4ACB]"
              type="range"
              min={0}
              max={1}
              step={0.05}
              value={draft[key] as number}
              onChange={(e) => set(key, Number(e.target.value) as never)}
              aria-label={label}
            />
          </div>
        ))}
        <p className="pt-3 text-xs leading-relaxed text-slate">
          These are balanced against each other, so raising one lowers the pull of the rest.
        </p>
      </Card>

      <div className="sticky bottom-4 flex items-center gap-3 rounded-2xl bg-linen px-5 py-4 shadow-pass">
        <p className="flex-1 text-sm text-slate">
          {dirty
            ? "You have unsaved changes."
            : justSaved
              ? "Saved. We will use these from now on."
              : "Everything is up to date."}
        </p>
        {dirty && (
          <button className="btn-ghost" onClick={load} disabled={busy}>
            Undo
          </button>
        )}
        <button className="btn-primary" onClick={save} disabled={!dirty || busy}>
          {busy ? "Saving" : "Save my rules"}
        </button>
      </div>
    </div>
  );
}

function Card({
  title,
  blurb,
  children,
}: {
  title: string;
  blurb?: string;
  children: React.ReactNode;
}) {
  return (
    <section className="rounded-2xl bg-linen px-6 py-6 shadow-pass sm:px-8">
      <h2 className="font-display text-xl font-semibold tracking-tight">{title}</h2>
      {blurb && <p className="mt-1 text-sm text-slate">{blurb}</p>}
      <div className="mt-5">{children}</div>
    </section>
  );
}

function Switch({
  label,
  hint,
  checked,
  onChange,
}: {
  label: string;
  hint?: string;
  checked: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <div className="flex items-start justify-between gap-6 border-b border-rule/60 py-3 last:border-0">
      <div className="min-w-0">
        <p className="text-sm font-medium">{label}</p>
        {hint && <p className="mt-0.5 text-xs leading-relaxed text-slate">{hint}</p>}
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        onClick={() => onChange(!checked)}
        className={`relative mt-0.5 h-6 w-11 shrink-0 rounded-full transition-colors ${
          checked ? "bg-accent" : "bg-rule"
        }`}
      >
        <span
          className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${
            checked ? "left-[22px]" : "left-0.5"
          }`}
        />
      </button>
    </div>
  );
}

function Money({
  label,
  hint,
  value,
  currency,
  onChange,
}: {
  label: string;
  hint?: string;
  value: number;
  currency: string;
  onChange: (v: number) => void;
}) {
  return (
    <div className="border-b border-rule/60 py-3 last:border-0">
      <label className="block">
        <span className="text-sm font-medium">{label}</span>
        <div className="mt-1.5 flex items-center gap-2">
          <span className="font-mono text-xs text-slate-muted">{currency}</span>
          <input
            className="field flex-1"
            type="number"
            min={0}
            step={1000}
            value={value}
            onChange={(e) => onChange(Number(e.target.value))}
          />
        </div>
      </label>
      <p className="mt-1 text-xs text-slate">{hint ?? `Currently ${money(value, currency)}.`}</p>
    </div>
  );
}

function Stepper({
  label,
  unit,
  hint,
  value,
  onChange,
}: {
  label: string;
  unit: string;
  hint?: string;
  value: number;
  onChange: (v: number) => void;
}) {
  return (
    <div className="border-b border-rule/60 py-3 last:border-0">
      <label className="block">
        <span className="text-sm font-medium">{label}</span>
        <div className="mt-1.5 flex items-center gap-2">
          <input
            className="field w-28"
            type="number"
            min={0}
            value={value}
            onChange={(e) => onChange(Number(e.target.value))}
          />
          <span className="text-xs text-slate">{unit}</span>
        </div>
      </label>
      {hint && <p className="mt-1 text-xs leading-relaxed text-slate">{hint}</p>}
    </div>
  );
}

function Choice({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: string[][];
  onChange: (v: string) => void;
}) {
  return (
    <div className="border-b border-rule/60 py-3 last:border-0">
      <p className="text-sm font-medium">{label}</p>
      <div className="mt-2 flex flex-wrap gap-2">
        {options.map(([key, text]) => (
          <button
            key={key}
            type="button"
            onClick={() => onChange(key)}
            className={`rounded-full border px-3.5 py-1.5 text-sm transition-colors ${
              value === key
                ? "border-accent bg-accent text-white"
                : "border-rule bg-white text-slate hover:border-accent/40"
            }`}
          >
            {text}
          </button>
        ))}
      </div>
    </div>
  );
}

function Text({
  label,
  hint,
  value,
  onChange,
}: {
  label: string;
  hint?: string;
  value: string;
  onChange: (v: string) => void;
}) {
  const [local, setLocal] = useState(value);
  useEffect(() => setLocal(value), [value]);
  return (
    <div className="border-b border-rule/60 py-3 last:border-0">
      <label className="block">
        <span className="text-sm font-medium">{label}</span>
        <input
          className="field mt-1.5"
          value={local}
          onChange={(e) => setLocal(e.target.value)}
          onBlur={() => onChange(local)}
          placeholder="e.g. AI, BA, VS"
        />
      </label>
      {hint && <p className="mt-1 text-xs leading-relaxed text-slate">{hint}</p>}
    </div>
  );
}

const splitCodes = (value: string) =>
  value
    .split(",")
    .map((c) => c.trim().toUpperCase())
    .filter(Boolean);
