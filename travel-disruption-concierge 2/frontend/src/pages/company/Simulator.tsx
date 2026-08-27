import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { Badge, ErrorNote, Eyebrow, Loading, Section, Strip } from "../../components/primitives";
import { api } from "../../lib/api";
import type { DemoConfig, Scenario } from "../../types";
import { useCurrentTrip } from "../../lib/trip-context";

export default function Simulator() {
  const [scenarios, setScenarios] = useState<Scenario[] | null>(null);
  const [config, setConfig] = useState<DemoConfig | null>(null);
  const [defaultTrip, setDefaultTrip] = useState("");
  const [busy, setBusy] = useState("");
  const [log, setLog] = useState<string[]>([]);
  const [error, setError] = useState("");
  const navigate = useNavigate();
  const { code, setCode } = useCurrentTrip();

  const load = useCallback(() => {
    api
      .scenarios()
      .then((data) => {
        setScenarios(data.scenarios);
        setConfig(data.config);
        setDefaultTrip(data.default_trip);
        setError("");
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  useEffect(load, [load]);

  if (error) return <ErrorNote message={error} />;
  if (!scenarios || !config) return <Loading label="Loading demo controls" />;

  const trip = code || defaultTrip;

  const run = async (scenario: Scenario) => {
    setBusy(scenario.key);
    try {
      const result = await api.runScenario(scenario.key, trip, scenario.key === "duplicate-event");
      setLog((current) => [
        `${new Date().toLocaleTimeString("en-GB", { hour12: false })}  ${scenario.key} → ${JSON.stringify(result).slice(0, 160)}`,
        ...current,
      ]);
      setCode(trip);
      await load();
      if (result?.run?.id) {
        navigate(`/company/trips/${trip}/recovery/${result.run.id}`);
      } else {
        navigate(`/company/trips/${trip}/recovery`);
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
    }
  };

  const patch = async (update: Partial<DemoConfig>) => {
    try {
      setConfig(await api.saveDemoConfig(update));
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const reset = async () => {
    setBusy("reset");
    try {
      await api.reset();
      setLog((current) => ["demo data reset to the seeded itinerary", ...current]);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
    }
  };

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Eyebrow>Controlled failures</Eyebrow>
          <h1 className="font-display text-3xl font-bold tracking-tight">Demo controls</h1>
          <p className="mt-1 max-w-prose text-sm text-slate">
            Nothing here is random. Each scenario writes a fixed configuration and then feeds the
            engine a flight-status event, so the same run happens every time.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <Badge tone="accent">trip {trip}</Badge>
          <button className="btn-ghost" onClick={reset} disabled={busy === "reset"}>
            {busy === "reset" ? "Resetting" : "Reset demo data"}
          </button>
        </div>
      </header>

      <Section title="Scenarios" eyebrow={`${scenarios.length} available`}>
        <div className="grid gap-2 lg:grid-cols-2">
          {scenarios.map((scenario) => (
            <Strip key={scenario.key} tone={scenario.key === "missed-connection" ? "accent" : "neutral"}>
              <div className="flex h-full flex-col gap-3">
                <div>
                  <Eyebrow>{scenario.key}</Eyebrow>
                  <p className="font-display text-sm font-semibold">{scenario.title}</p>
                  <p className="mt-1 text-sm text-slate">{scenario.description}</p>
                </div>
                <div className="mt-auto flex items-center justify-between gap-3">
                  <span className="font-mono text-[11px] text-slate-muted">
                    {Object.keys(scenario.overrides).length
                      ? Object.entries(scenario.overrides)
                          .map(([k, v]) => `${k}=${JSON.stringify(v)}`)
                          .join(" · ")
                      : "no failure injection"}
                  </span>
                  <button
                    className="btn-primary shrink-0"
                    onClick={() => run(scenario)}
                    disabled={Boolean(busy)}
                  >
                    {busy === scenario.key ? "Running" : "Run"}
                  </button>
                </div>
              </div>
            </Strip>
          ))}
        </div>
      </Section>

      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Failure injection" eyebrow="Applied to the next run">
          <div className="card space-y-3 px-5 py-4">
            <Row
              label="Revalidation fails at rank"
              hint="Comma separated ranks, e.g. 1"
              value={config.fail_revalidation_ranks.join(", ")}
              onChange={(v) => patch({ fail_revalidation_ranks: parseRanks(v) })}
            />
            <Row
              label="Booking fails at rank"
              hint="Transient on the first attempt, permanent on the second"
              value={config.fail_booking_ranks.join(", ")}
              onChange={(v) => patch({ fail_booking_ranks: parseRanks(v) })}
            />
            <Check
              label="Hotel update fails"
              checked={config.hotel_update_fails}
              onChange={(v) => patch({ hotel_update_fails: v })}
            />
            <Check
              label="Notification delivery fails"
              checked={config.notification_fails}
              onChange={(v) => patch({ notification_fails: v })}
            />
            <Check
              label="Return no alternatives at all"
              checked={config.force_no_alternatives}
              onChange={(v) => patch({ force_no_alternatives: v })}
            />
            <Row
              label="Step latency multiplier"
              hint="Slows the visible timeline down for presentations"
              value={String(config.latency_multiplier)}
              onChange={(v) => patch({ latency_multiplier: Number(v) || 1 })}
            />
          </div>
        </Section>

        <Section title="Console" eyebrow="Recent actions">
          <div className="card max-h-72 overflow-auto px-4 py-3 font-mono text-[11px] leading-relaxed">
            {log.length === 0 ? (
              <p className="text-slate-muted">Run a scenario to see the response here.</p>
            ) : (
              log.map((line, index) => (
                <p key={index} className="truncate text-slate">
                  {line}
                </p>
              ))
            )}
          </div>
          <p className="mt-3 text-xs text-slate">
            To watch the approval gate, lower the auto-rebook ceiling on the policy screen to about
            INR 40 000 and run the missed connection again.
          </p>
          <p className="mt-2 text-xs text-slate">
            If the trip's policy asks the traveller first, a scenario stops at detection and waits.
            Open the traveller view to press <span className="font-medium">Find me a new flight</span>,
            or start it here on their behalf.
          </p>
        </Section>
      </div>
    </div>
  );
}

function Row({
  label,
  hint,
  value,
  onChange,
}: {
  label: string;
  hint?: string;
  value: string;
  onChange: (value: string) => void;
}) {
  const [local, setLocal] = useState(value);
  useEffect(() => setLocal(value), [value]);
  return (
    <div className="border-b border-rule pb-3 last:border-0">
      <span className="label">{label}</span>
      <input
        className="field"
        value={local}
        onChange={(e) => setLocal(e.target.value)}
        onBlur={() => onChange(local)}
      />
      {hint && <p className="mt-1 text-xs text-slate">{hint}</p>}
    </div>
  );
}

function Check({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: (value: boolean) => void;
}) {
  return (
    <label className="flex cursor-pointer items-center justify-between gap-4 border-b border-rule pb-3 last:border-0">
      <span className="text-sm">{label}</span>
      <input
        type="checkbox"
        className="h-4 w-4 accent-[#2B4ACB]"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
      />
    </label>
  );
}

const parseRanks = (value: string) =>
  value
    .split(",")
    .map((part) => Number(part.trim()))
    .filter((n) => Number.isFinite(n) && n > 0);
