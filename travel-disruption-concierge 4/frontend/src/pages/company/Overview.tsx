import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { DailyBars, Donut, Gauge, RankedBars, StatBig } from "../../components/charts";
import { ErrorNote, Eyebrow, Loading, Section } from "../../components/primitives";
import { api } from "../../lib/api";
import { money, titleise } from "../../lib/format";
import type { BusinessMetrics } from "../../types";

export default function Overview() {
  const [data, setData] = useState<BusinessMetrics | null>(null);
  const [error, setError] = useState("");
  const [days, setDays] = useState(14);

  const load = useCallback(() => {
    api
      .businessMetrics(days)
      .then((d) => {
        setData(d);
        setError("");
      })
      .catch((e: Error) => setError(e.message));
  }, [days]);

  useEffect(load, [load]);

  if (error) return <ErrorNote message={error} />;
  if (!data) return <Loading label="Loading business metrics" />;

  const { adoption, automation, effort, spend, demand, strain } = data;

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Eyebrow>Business view</Eyebrow>
          <h1 className="font-display text-3xl font-bold tracking-tight">Overview</h1>
          <p className="mt-1 max-w-prose text-sm text-slate">
            What the concierge is handling, how much of it needs a human, and what that is worth.
          </p>
        </div>
        <div className="flex gap-1 rounded-md border border-rule bg-white p-1">
          {[7, 14, 30].map((d) => (
            <button
              key={d}
              onClick={() => setDays(d)}
              className={`rounded px-3 py-1 font-mono text-xs transition-colors ${
                days === d ? "bg-accent text-white" : "text-slate hover:bg-strip"
              }`}
            >
              {d}d
            </button>
          ))}
        </div>
      </header>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatBig
          label="Travellers covered"
          value={adoption.travellers}
          hint={`${adoption.trips} trips · ${adoption.flights_monitored} flights under watch`}
        />
        <StatBig
          label="Disruptions handled"
          value={demand.disruptions_total}
          tone="red"
          hint={`${demand.disruptions_in_window} in the last ${data.window_days} days`}
        />
        <Gauge
          pct={automation.automation_rate_pct}
          label="Resolved without a human"
          hint={`${automation.hands_off} of ${automation.runs_finished} finished recoveries needed nobody`}
        />
        <StatBig
          label="Agent time saved"
          value={effort.agent_hours_saved}
          unit="hrs"
          tone="green"
          hint={`At ${effort.manual_baseline_minutes} min of manual handling per case`}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Section title="Demand over time" eyebrow="Detected against resolved">
          <div className="card px-5 py-5">
            <DailyBars series={demand.series} />
          </div>
        </Section>

        <Section title="How recoveries end" eyebrow="Outcome mix">
          <div className="card px-5 py-5">
            <Donut
              centreValue={String(automation.runs_finished)}
              centreLabel="recoveries finished"
              segments={[
                { label: "Completed", value: automation.completed, colour: "#17795E" },
                { label: "Partial", value: automation.partial, colour: "#C9800B" },
                { label: "Escalated", value: automation.failed, colour: "#C0392B" },
              ]}
            />
          </div>
        </Section>
      </div>

      <Section title="What it costs and what it returns" eyebrow="Unit economics">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <StatBig
            label="Rebooking spend"
            value={money(spend.rebooking_spend, spend.currency)}
            hint={`${spend.bookings_confirmed} bookings confirmed`}
          />
          <StatBig
            label="Average fare"
            value={money(spend.average_fare, spend.currency)}
            hint="Per rebooked passenger, after policy filtering"
          />
          <StatBig
            label="Machine time"
            value={effort.machine_minutes_spent}
            unit="min"
            tone="accent"
            hint={`Mean ${effort.mean_recovery_seconds}s per recovery, start to notification`}
          />
          <StatBig
            label="Cases needing a person"
            value={automation.human_touched}
            tone={automation.human_touched ? "amber" : "green"}
            hint="Approvals over the spending cap, or hotels that refused"
          />
        </div>
        <p className="mt-3 max-w-prose text-xs leading-relaxed text-slate">
          Time saved is stated, not inferred: it assumes {effort.manual_baseline_minutes} minutes of
          agent handling for a case the engine closed on its own. Replace that figure in{" "}
          <code className="font-mono">app/api/ops.py</code> with your own desk's number and every
          derived total moves with it.
        </p>
      </Section>

      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Where policy bites" eyebrow="Why options get ruled out">
          <div className="card px-5 py-5">
            <RankedBars data={strain.rejection_reasons} colour="#C0392B" />
            <p className="mt-4 border-t border-rule pt-3 text-xs leading-relaxed text-slate">
              {strain.offers_evaluated} candidate itineraries evaluated in total. A reason appearing
              repeatedly is usually a policy worth revisiting, not a supply problem.
            </p>
          </div>
        </Section>

        <Section title="What is breaking" eyebrow="Disruption mix">
          <div className="card px-5 py-5">
            <RankedBars
              data={Object.fromEntries(
                Object.entries(demand.by_type).map(([k, v]) => [titleise(k), v]),
              )}
            />
            <div className="mt-5 grid grid-cols-2 gap-3 border-t border-rule pt-4">
              <div>
                <Eyebrow>Notifications sent</Eyebrow>
                <p className="mt-1 font-mono text-xl tabular">{strain.notifications_sent}</p>
              </div>
              <div>
                <Eyebrow>Trips per traveller</Eyebrow>
                <p className="mt-1 font-mono text-xl tabular">{adoption.trips_per_traveller}</p>
              </div>
            </div>
          </div>
        </Section>
      </div>

      <div className="flex flex-wrap gap-3">
        <Link className="btn-ghost" to="/company/operations">
          Live operations board
        </Link>
        <Link className="btn-ghost" to="/company/audit">
          Audit and technical metrics
        </Link>
        <Link className="btn-ghost" to="/company/simulator">
          Scenario simulator
        </Link>
      </div>
    </div>
  );
}
