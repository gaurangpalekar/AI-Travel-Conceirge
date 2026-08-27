import { useCallback, useEffect, useState } from "react";

import { api } from "../../lib/api";
import { money } from "../../lib/format";
import type { Policy, Trip } from "../../types";

const CABINS = [
  ["ECONOMY", "Economy"],
  ["PREMIUM_ECONOMY", "Premium"],
  ["BUSINESS", "Business"],
  ["FIRST", "First"],
];

type Tab = "details" | "rules";

interface Details {
  full_name: string;
  email: string;
  phone: string;
  loyalty_tier: string;
}

/**
 * A slide-over rather than a page: editing your own details should never make
 * you lose your place in a trip you are in the middle of reading.
 */
export default function ProfilePanel({
  tripCode,
  open,
  onClose,
  onSaved,
}: {
  tripCode: string;
  open: boolean;
  onClose: () => void;
  onSaved?: () => void;
}) {
  const [tab, setTab] = useState<Tab>("details");
  const [savedDetails, setSavedDetails] = useState<Details | null>(null);
  const [details, setDetails] = useState<Details | null>(null);
  const [savedPolicy, setSavedPolicy] = useState<Policy | null>(null);
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [busy, setBusy] = useState(false);
  const [flash, setFlash] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(() => {
    Promise.all([api.trip(tripCode), api.policy(tripCode)])
      .then(([trip, p]: [Trip, Policy]) => {
        const d = {
          full_name: trip.traveller.full_name,
          email: trip.traveller.email,
          phone: trip.traveller.phone,
          loyalty_tier: trip.traveller.loyalty_tier,
        };
        setSavedDetails(d);
        setDetails(d);
        setSavedPolicy(p);
        setPolicy(p);
        setError("");
      })
      .catch((e: Error) => setError(e.message));
  }, [tripCode]);

  useEffect(() => {
    if (open) load();
  }, [open, load]);

  // Escape closes, and the page behind must not scroll under the panel.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = previous;
    };
  }, [open, onClose]);

  if (!open) return null;

  const detailsDirty = JSON.stringify(savedDetails) !== JSON.stringify(details);
  const policyDirty = JSON.stringify(savedPolicy) !== JSON.stringify(policy);
  const dirty = tab === "details" ? detailsDirty : policyDirty;

  const setD = <K extends keyof Details>(key: K, value: Details[K]) => {
    if (details) setDetails({ ...details, [key]: value });
    setFlash("");
  };
  const setP = <K extends keyof Policy>(key: K, value: Policy[K]) => {
    if (policy) setPolicy({ ...policy, [key]: value });
    setFlash("");
  };

  const save = async () => {
    setBusy(true);
    try {
      if (tab === "details" && details) {
        const updated = await api.saveTraveller(tripCode, details);
        const d = {
          full_name: updated.full_name,
          email: updated.email,
          phone: updated.phone,
          loyalty_tier: updated.loyalty_tier,
        };
        setSavedDetails(d);
        setDetails(d);
        setFlash("Your details are saved.");
      } else if (policy) {
        const updated = await api.savePolicy(tripCode, policy);
        setSavedPolicy(updated);
        setPolicy(updated);
        setFlash("Your rules are saved. We will use them from now on.");
      }
      setError("");
      onSaved?.();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <button
        type="button"
        aria-label="Close profile"
        onClick={onClose}
        className="absolute inset-0 bg-ink/25 backdrop-blur-[2px]"
      />

      <aside
        role="dialog"
        aria-modal="true"
        aria-label="Your profile"
        className="relative flex h-full w-full max-w-md animate-slideover flex-col bg-sand shadow-lift"
      >
        <header className="flex items-start justify-between gap-4 border-b border-rule/70 px-6 py-5">
          <div className="flex items-center gap-3">
            <span className="flex h-11 w-11 items-center justify-center rounded-full bg-ink font-display text-base font-semibold text-white">
              {initials(savedDetails?.full_name ?? "")}
            </span>
            <div>
              <p className="font-display text-lg font-semibold tracking-tight">
                {savedDetails?.full_name ?? "Your profile"}
              </p>
              <p className="font-mono text-[11px] uppercase tracking-[0.16em] text-slate-muted">
                {savedDetails?.loyalty_tier ?? ""}
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="rounded-full px-2 py-1 text-xl leading-none text-slate hover:bg-rule/40"
            aria-label="Close"
          >
            ×
          </button>
        </header>

        <div className="flex gap-1 border-b border-rule/70 px-6 pt-3">
          {(
            [
              ["details", "Your details"],
              ["rules", "Your rules"],
            ] as [Tab, string][]
          ).map(([key, label]) => (
            <button
              key={key}
              onClick={() => setTab(key)}
              className={`-mb-px border-b-2 px-3 pb-2.5 font-display text-sm font-semibold transition-colors ${
                tab === key
                  ? "border-accent text-accent"
                  : "border-transparent text-slate hover:text-ink"
              }`}
            >
              {label}
              {((key === "details" && detailsDirty) || (key === "rules" && policyDirty)) && (
                <span className="ml-1.5 inline-block h-1.5 w-1.5 rounded-full bg-signal-amber" />
              )}
            </button>
          ))}
        </div>

        <div className="flex-1 overflow-y-auto px-6 py-5">
          {error && (
            <p className="mb-4 rounded-lg border border-signal-red/25 bg-signal-redSoft px-3 py-2 font-mono text-xs text-signal-red">
              {error}
            </p>
          )}

          {!details || !policy ? (
            <div className="h-40 animate-pulsedot rounded-xl bg-linen" />
          ) : tab === "details" ? (
            <div className="space-y-1">
              <Text label="Name" value={details.full_name} onChange={(v) => setD("full_name", v)} />
              <Text
                label="Email"
                hint="Where we send your rebooking confirmations."
                value={details.email}
                onChange={(v) => setD("email", v)}
              />
              <Text
                label="Phone"
                hint="Used only if we need to reach you urgently."
                value={details.phone}
                onChange={(v) => setD("phone", v)}
              />
              <div className="border-b border-rule/60 py-3">
                <p className="text-sm font-medium">Loyalty tier</p>
                <p className="mt-1 font-mono text-sm tabular text-slate">{details.loyalty_tier}</p>
                <p className="mt-1 text-xs text-slate">
                  Set by the airline from your flown miles — not editable here.
                </p>
              </div>
            </div>
          ) : (
            <div className="space-y-6">
              <Group title="When something breaks">
                <Switch
                  label="Ask me before booking anything"
                  hint="We find your options and wait. Turn this off and we simply sort it out."
                  checked={policy.require_traveller_consent}
                  onChange={(v) => setP("require_traveller_consent", v)}
                />
                <Switch
                  label="Update my hotel automatically"
                  hint="So your room is held when you land later than planned."
                  checked={policy.auto_hotel_update_enabled}
                  onChange={(v) => setP("auto_hotel_update_enabled", v)}
                />
              </Group>

              <Group title="Money">
                <Num
                  label="The most you would ever pay"
                  prefix={policy.currency}
                  step={1000}
                  value={policy.max_price}
                  hint={`Currently ${money(policy.max_price, policy.currency)}.`}
                  onChange={(v) => setP("max_price", v)}
                />
                <Num
                  label="Book without checking, up to"
                  prefix={policy.currency}
                  step={1000}
                  value={policy.auto_rebook_max_price}
                  hint="Anything dearer stops and waits for you."
                  onChange={(v) => setP("auto_rebook_max_price", v)}
                />
              </Group>

              <Group title="How you like to fly">
                <Pills
                  label="Never below this cabin"
                  value={policy.min_cabin}
                  options={CABINS}
                  onChange={(v) => setP("min_cabin", v)}
                />
                <Pills
                  label="Most stops you will accept"
                  value={String(policy.max_stops)}
                  options={[
                    ["0", "Non-stop"],
                    ["1", "One stop"],
                    ["2", "Two stops"],
                  ]}
                  onChange={(v) => setP("max_stops", Number(v))}
                />
                <Text
                  label="Airlines you prefer"
                  hint="Two-letter codes, comma separated."
                  value={policy.preferred_airlines.join(", ")}
                  onChange={(v) => setP("preferred_airlines", codes(v))}
                />
                <Text
                  label="Airlines to avoid"
                  hint="We will not book these at all."
                  value={policy.blocked_airlines.join(", ")}
                  onChange={(v) => setP("blocked_airlines", codes(v))}
                />
                <Switch
                  label="Overnight layovers are fine"
                  checked={policy.allow_overnight_layover}
                  onChange={(v) => setP("allow_overnight_layover", v)}
                />
                <Switch
                  label="I can change airports"
                  hint="For example landing at Gatwick instead of Heathrow."
                  checked={policy.allow_airport_change}
                  onChange={(v) => setP("allow_airport_change", v)}
                />
              </Group>

              <Group title="Connections">
                <Num
                  label="Least time between flights"
                  suffix="minutes"
                  value={policy.minimum_connection_minutes}
                  onChange={(v) => setP("minimum_connection_minutes", v)}
                />
                <Num
                  label="Extra breathing room"
                  suffix="minutes"
                  hint="Added on top of the walk between terminals."
                  value={policy.safety_buffer_minutes}
                  onChange={(v) => setP("safety_buffer_minutes", v)}
                />
                <Num
                  label="Latest you would accept arriving"
                  suffix="min late"
                  value={policy.max_arrival_delay_minutes}
                  onChange={(v) => setP("max_arrival_delay_minutes", v)}
                />
              </Group>

              <Group title="What matters most to you">
                {(
                  [
                    ["weight_cost", "Keeping the cost down"],
                    ["weight_arrival", "Getting there soonest"],
                    ["weight_stops", "Fewest stops"],
                    ["weight_airline", "An airline you like"],
                    ["weight_risk", "A comfortable connection"],
                  ] as [keyof Policy, string][]
                ).map(([key, label]) => (
                  <div key={key} className="border-b border-rule/60 py-3 last:border-0">
                    <div className="flex items-baseline justify-between gap-4">
                      <span className="text-sm">{label}</span>
                      <span className="font-mono text-xs tabular text-slate-muted">
                        {Math.round((policy[key] as number) * 100)}%
                      </span>
                    </div>
                    <input
                      className="mt-2 w-full accent-[#2B4ACB]"
                      type="range"
                      min={0}
                      max={1}
                      step={0.05}
                      value={policy[key] as number}
                      onChange={(e) => setP(key, Number(e.target.value) as never)}
                      aria-label={label}
                    />
                  </div>
                ))}
                <p className="pt-2 text-xs leading-relaxed text-slate">
                  These are balanced against each other, so raising one lowers the pull of the rest.
                </p>
              </Group>
            </div>
          )}
        </div>

        <footer className="flex items-center gap-3 border-t border-rule/70 bg-linen px-6 py-4">
          <p className="flex-1 text-xs text-slate">
            {dirty ? "You have unsaved changes." : flash || "Everything is up to date."}
          </p>
          {dirty && (
            <button className="btn-ghost" onClick={load} disabled={busy}>
              Undo
            </button>
          )}
          <button className="btn-primary" onClick={save} disabled={!dirty || busy}>
            {busy ? "Saving" : "Save"}
          </button>
        </footer>
      </aside>
    </div>
  );
}

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h3 className="mb-1 font-mono text-[11px] uppercase tracking-[0.16em] text-slate-muted">
        {title}
      </h3>
      <div className="rounded-xl bg-linen px-4 py-1 shadow-strip">{children}</div>
    </section>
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
        />
      </label>
      {hint && <p className="mt-1 text-xs leading-relaxed text-slate">{hint}</p>}
    </div>
  );
}

function Num({
  label,
  hint,
  prefix,
  suffix,
  step = 1,
  value,
  onChange,
}: {
  label: string;
  hint?: string;
  prefix?: string;
  suffix?: string;
  step?: number;
  value: number;
  onChange: (v: number) => void;
}) {
  return (
    <div className="border-b border-rule/60 py-3 last:border-0">
      <label className="block">
        <span className="text-sm font-medium">{label}</span>
        <span className="mt-1.5 flex items-center gap-2">
          {prefix && <span className="font-mono text-xs text-slate-muted">{prefix}</span>}
          <input
            className="field flex-1"
            type="number"
            min={0}
            step={step}
            value={value}
            onChange={(e) => onChange(Number(e.target.value))}
          />
          {suffix && <span className="whitespace-nowrap text-xs text-slate">{suffix}</span>}
        </span>
      </label>
      {hint && <p className="mt-1 text-xs leading-relaxed text-slate">{hint}</p>}
    </div>
  );
}

function Pills({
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
      <div className="mt-2 flex flex-wrap gap-1.5">
        {options.map(([key, text]) => (
          <button
            key={key}
            type="button"
            onClick={() => onChange(key)}
            className={`rounded-full border px-3 py-1 text-xs transition-colors ${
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
    <div className="flex items-start justify-between gap-4 border-b border-rule/60 py-3 last:border-0">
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

const codes = (value: string) =>
  value
    .split(",")
    .map((c) => c.trim().toUpperCase())
    .filter(Boolean);

const initials = (name: string) =>
  name
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("") || "··";
