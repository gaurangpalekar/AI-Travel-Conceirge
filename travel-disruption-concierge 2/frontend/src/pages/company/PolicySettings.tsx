import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";

import { Badge, ErrorNote, Eyebrow, Loading, Section } from "../../components/primitives";
import { api } from "../../lib/api";
import type { Policy } from "../../types";

const CABINS = ["ECONOMY", "PREMIUM_ECONOMY", "BUSINESS", "FIRST"];

export default function PolicySettings() {
  const { code = "" } = useParams();
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [draft, setDraft] = useState<Policy | null>(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);

  const load = useCallback(() => {
    api
      .policy(code)
      .then((p) => {
        setPolicy(p);
        setDraft(p);
        setError("");
      })
      .catch((e: Error) => setError(e.message));
  }, [code]);

  useEffect(load, [load]);

  if (error) return <ErrorNote message={error} />;
  if (!policy || !draft) return <Loading label="Loading policy" />;

  const set = <K extends keyof Policy>(key: K, value: Policy[K]) => {
    setDraft({ ...draft, [key]: value });
    setSaved(false);
  };

  const save = async () => {
    setSaving(true);
    try {
      const updated = await api.savePolicy(code, draft);
      setPolicy(updated);
      setDraft(updated);
      setSaved(true);
      setError("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  const dirty = JSON.stringify(policy) !== JSON.stringify(draft);
  const weightTotal =
    draft.weight_cost + draft.weight_arrival + draft.weight_stops + draft.weight_airline + draft.weight_risk;

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Eyebrow>{code}</Eyebrow>
          <h1 className="font-display text-3xl font-bold tracking-tight">Policy settings</h1>
          <p className="mt-1 max-w-prose text-sm text-slate">
            These rules are applied deterministically: every candidate is filtered against them, then
            the survivors are scored with the weights below.
          </p>
        </div>
        <div className="flex items-center gap-3">
          {saved && !dirty && <Badge tone="green">Saved</Badge>}
          <button className="btn-ghost" onClick={load} disabled={!dirty}>
            Discard
          </button>
          <button className="btn-primary" onClick={save} disabled={!dirty || saving}>
            {saving ? "Saving" : "Save policy"}
          </button>
        </div>
      </header>

      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Money" eyebrow="Hard limits">
          <div className="card space-y-4 px-5 py-4">
            <Field label={`Budget ceiling (${draft.currency})`} hint="Anything dearer is rejected outright.">
              <input
                className="field"
                type="number"
                value={draft.max_price}
                onChange={(e) => set("max_price", Number(e.target.value))}
              />
            </Field>
            <Field
              label={`Auto-rebook ceiling (${draft.currency})`}
              hint="Above this the engine pauses and asks a human."
            >
              <input
                className="field"
                type="number"
                value={draft.auto_rebook_max_price}
                onChange={(e) => set("auto_rebook_max_price", Number(e.target.value))}
              />
            </Field>
            <Toggle
              label="Automatic rebooking"
              checked={draft.auto_rebook_enabled}
              onChange={(v) => set("auto_rebook_enabled", v)}
            />
            <Toggle
              label="Ask the traveller before rebooking"
              checked={draft.require_traveller_consent}
              onChange={(v) => set("require_traveller_consent", v)}
            />
            <Toggle
              label="Automatic hotel updates"
              checked={draft.auto_hotel_update_enabled}
              onChange={(v) => set("auto_hotel_update_enabled", v)}
            />
          </div>
        </Section>

        <Section title="Comfort" eyebrow="Cabin, stops and airlines">
          <div className="card space-y-4 px-5 py-4">
            <Field label="Minimum cabin">
              <select
                className="field"
                value={draft.min_cabin}
                onChange={(e) => set("min_cabin", e.target.value)}
              >
                {CABINS.map((cabin) => (
                  <option key={cabin} value={cabin}>
                    {cabin.replace("_", " ").toLowerCase()}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Maximum stops">
              <input
                className="field"
                type="number"
                min={0}
                max={3}
                value={draft.max_stops}
                onChange={(e) => set("max_stops", Number(e.target.value))}
              />
            </Field>
            <Field label="Preferred airlines" hint="Two-letter codes, comma separated.">
              <input
                className="field"
                value={draft.preferred_airlines.join(", ")}
                onChange={(e) => set("preferred_airlines", splitCodes(e.target.value))}
              />
            </Field>
            <Field label="Blocked airlines">
              <input
                className="field"
                value={draft.blocked_airlines.join(", ")}
                onChange={(e) => set("blocked_airlines", splitCodes(e.target.value))}
              />
            </Field>
          </div>
        </Section>

        <Section title="Timing" eyebrow="What counts as a legal connection">
          <div className="card space-y-4 px-5 py-4">
            <Field label="Minimum connection time (minutes)">
              <input
                className="field"
                type="number"
                value={draft.minimum_connection_minutes}
                onChange={(e) => set("minimum_connection_minutes", Number(e.target.value))}
              />
            </Field>
            <Field label="Safety buffer (minutes)" hint="Added on top of the transfer time.">
              <input
                className="field"
                type="number"
                value={draft.safety_buffer_minutes}
                onChange={(e) => set("safety_buffer_minutes", Number(e.target.value))}
              />
            </Field>
            <Field label="Maximum arrival delay (minutes)" hint="Versus the original arrival time.">
              <input
                className="field"
                type="number"
                value={draft.max_arrival_delay_minutes}
                onChange={(e) => set("max_arrival_delay_minutes", Number(e.target.value))}
              />
            </Field>
            <Field label="Minimum layover on alternatives (minutes)">
              <input
                className="field"
                type="number"
                value={draft.min_layover_minutes}
                onChange={(e) => set("min_layover_minutes", Number(e.target.value))}
              />
            </Field>
            <Toggle
              label="Allow airport changes"
              checked={draft.allow_airport_change}
              onChange={(v) => set("allow_airport_change", v)}
            />
            <Toggle
              label="Allow overnight layovers"
              checked={draft.allow_overnight_layover}
              onChange={(v) => set("allow_overnight_layover", v)}
            />
          </div>
        </Section>

        <Section title="Ranking weights" eyebrow={`Normalised to 1.00 on save · now ${weightTotal.toFixed(2)}`}>
          <div className="card space-y-4 px-5 py-4">
            {(
              [
                ["weight_cost", "Cost"],
                ["weight_arrival", "Arrival time"],
                ["weight_stops", "Stops"],
                ["weight_airline", "Airline preference"],
                ["weight_risk", "Connection risk"],
              ] as [keyof Policy, string][]
            ).map(([key, label]) => (
              <div key={key}>
                <div className="flex items-baseline justify-between">
                  <span className="label mb-0">{label}</span>
                  <span className="font-mono text-sm tabular">
                    {(draft[key] as number).toFixed(2)}
                  </span>
                </div>
                <input
                  className="mt-1 w-full accent-[#2B4ACB]"
                  type="range"
                  min={0}
                  max={1}
                  step={0.05}
                  value={draft[key] as number}
                  onChange={(e) => set(key, Number(e.target.value) as never)}
                />
              </div>
            ))}
            <p className="text-xs text-slate">
              Lower scores win. Each factor is normalised across the surviving candidates, multiplied
              by its weight and summed, so the ranking is reproducible for a given search result.
            </p>
          </div>
        </Section>
      </div>
    </div>
  );
}

function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <span className="label">{label}</span>
      {children}
      {hint && <p className="mt-1 text-xs text-slate">{hint}</p>}
    </div>
  );
}

function Toggle({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: (value: boolean) => void;
}) {
  return (
    <label className="flex cursor-pointer items-center justify-between gap-4 border-t border-rule pt-3">
      <span className="text-sm">{label}</span>
      <span
        role="switch"
        aria-checked={checked}
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            onChange(!checked);
          }
        }}
        onClick={() => onChange(!checked)}
        className={`relative h-6 w-11 shrink-0 rounded-full transition-colors ${
          checked ? "bg-accent" : "bg-rule"
        }`}
      >
        <span
          className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${
            checked ? "left-[22px]" : "left-0.5"
          }`}
        />
      </span>
    </label>
  );
}

const splitCodes = (value: string) =>
  value
    .split(",")
    .map((code) => code.trim().toUpperCase())
    .filter(Boolean);
