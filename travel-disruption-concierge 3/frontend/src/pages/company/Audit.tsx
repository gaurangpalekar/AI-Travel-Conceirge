import { useCallback, useEffect, useState } from "react";

import { Badge, ErrorNote, Eyebrow, Loading, MetricTile, Section } from "../../components/primitives";
import { api } from "../../lib/api";
import { clock, titleise } from "../../lib/format";
import type { AuditEntry, Metrics, NotificationMessage } from "../../types";

export default function Audit() {
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const [notes, setNotes] = useState<NotificationMessage[]>([]);
  const [filter, setFilter] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(() => {
    Promise.all([api.metrics(), api.audit({ limit: 250 }), api.notifications()])
      .then(([m, a, n]) => {
        setMetrics(m);
        setAudit(a);
        setNotes(n);
        setError("");
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  useEffect(load, [load]);

  if (error) return <ErrorNote message={error} />;
  if (!metrics) return <Loading label="Loading metrics" />;

  const visible = filter
    ? audit.filter((entry) =>
        `${entry.action} ${entry.actor} ${entry.entity_type}`.toLowerCase().includes(filter.toLowerCase()),
      )
    : audit;

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Eyebrow>Observability</Eyebrow>
          <h1 className="font-display text-3xl font-bold tracking-tight">Operations</h1>
          <p className="mt-1 text-sm text-slate">
            Every decision the engine makes is written to the audit log with a correlation id.
          </p>
        </div>
        <button className="btn-ghost" onClick={load}>
          Refresh
        </button>
      </header>

      <div className="flex flex-wrap gap-2">
        {Object.entries(metrics.providers).map(([kind, name]) => (
          <Badge key={kind} tone={name.startsWith("mock") ? "neutral" : "accent"}>
            {kind}: {name}
          </Badge>
        ))}
      </div>

      <Section title="Recovery performance" eyebrow="Across all runs">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <MetricTile label="Runs" value={metrics.runs.total} hint={`${metrics.runs.in_flight} in flight`} />
          <MetricTile
            label="Success rate"
            value={`${metrics.runs.success_rate_pct}%`}
            tone={metrics.runs.success_rate_pct >= 80 ? "green" : "amber"}
            hint={`${metrics.runs.partial_success} partial · ${metrics.runs.failed} failed`}
          />
          <MetricTile
            label="Mean recovery"
            value={`${metrics.runs.avg_duration_seconds}s`}
            hint={`p95 ${metrics.runs.p95_duration_seconds}s`}
          />
          <MetricTile
            label="Auto-rebooked"
            value={metrics.runs.auto_rebooked}
            tone="green"
            hint="no human touched these"
          />
          <MetricTile label="Offers evaluated" value={metrics.offers.evaluated} />
          <MetricTile
            label="Within policy"
            value={metrics.offers.policy_valid}
            hint={`${metrics.offers.policy_rejected} rejected`}
          />
          <MetricTile
            label="Bookings confirmed"
            value={metrics.bookings.confirmed}
            tone="green"
            hint={`${metrics.bookings.failed} failed · retry rate ${metrics.bookings.retry_rate_pct}%`}
          />
          <MetricTile
            label="Notifications sent"
            value={metrics.notifications.sent}
            hint={`${metrics.notifications.failed} failed`}
          />
        </div>
      </Section>

      {Object.keys(metrics.offers.rejection_reasons).length > 0 && (
        <Section title="Why candidates were rejected" eyebrow="Policy filter breakdown">
          <div className="card px-5 py-4">
            <ul className="space-y-2">
              {Object.entries(metrics.offers.rejection_reasons)
                .sort((a, b) => b[1] - a[1])
                .map(([code, count]) => {
                  const max = Math.max(...Object.values(metrics.offers.rejection_reasons));
                  return (
                    <li key={code} className="flex items-center gap-3">
                      <span className="w-56 shrink-0 font-mono text-xs">{code}</span>
                      <span className="h-2 flex-1 overflow-hidden rounded-full bg-strip">
                        <span
                          className="block h-full rounded-full bg-signal-red/60"
                          style={{ width: `${(count / max) * 100}%` }}
                        />
                      </span>
                      <span className="w-8 text-right font-mono text-xs tabular">{count}</span>
                    </li>
                  );
                })}
            </ul>
          </div>
        </Section>
      )}

      <Section
        title="Audit log"
        eyebrow={`${visible.length} of ${metrics.audit_entries} entries`}
        action={
          <input
            className="field max-w-xs"
            placeholder="filter by action"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
        }
      >
        <div className="card max-h-[32rem] overflow-auto">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-strip">
              <tr className="border-b border-rule">
                <th className="px-4 py-2 font-mono text-[10px] uppercase tracking-wider text-slate-muted">Time</th>
                <th className="px-4 py-2 font-mono text-[10px] uppercase tracking-wider text-slate-muted">Actor</th>
                <th className="px-4 py-2 font-mono text-[10px] uppercase tracking-wider text-slate-muted">Action</th>
                <th className="px-4 py-2 font-mono text-[10px] uppercase tracking-wider text-slate-muted">Entity</th>
                <th className="px-4 py-2 font-mono text-[10px] uppercase tracking-wider text-slate-muted">Data</th>
              </tr>
            </thead>
            <tbody className="font-mono tabular">
              {visible.map((entry) => (
                <tr key={entry.id} className="border-b border-rule/50 align-top">
                  <td className="whitespace-nowrap px-4 py-2 text-slate-muted">{clock(entry.created_at)}</td>
                  <td className="whitespace-nowrap px-4 py-2">{entry.actor}</td>
                  <td className="whitespace-nowrap px-4 py-2 text-accent">{entry.action}</td>
                  <td className="whitespace-nowrap px-4 py-2 text-slate">
                    {entry.entity_type}
                    {entry.entity_id ? ` ${entry.entity_id.slice(0, 8)}` : ""}
                  </td>
                  <td className="max-w-md truncate px-4 py-2 text-slate-muted">
                    {JSON.stringify(entry.data)}
                  </td>
                </tr>
              ))}
              {visible.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-4 py-6 text-center font-sans text-slate">
                    Nothing matches that filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Section>

      <Section title="Notification outbox" eyebrow={`${notes.length} message(s)`}>
        <div className="space-y-2">
          {notes.map((note) => (
            <article key={note.id} className="card px-5 py-4">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <p className="font-display text-sm font-semibold">{note.subject}</p>
                <span className="font-mono text-[11px] text-slate-muted">
                  {clock(note.created_at)} · {note.channel} · {titleise(note.status)}
                </span>
              </div>
              <p className="mt-1 font-mono text-[11px] text-slate-muted">{note.recipient}</p>
              <pre className="mt-2 whitespace-pre-wrap font-sans text-xs text-slate">{note.body}</pre>
            </article>
          ))}
          {notes.length === 0 && (
            <p className="rounded-md border border-dashed border-rule px-4 py-6 text-center text-sm text-slate">
              Nothing has been sent yet.
            </p>
          )}
        </div>
      </Section>
    </div>
  );
}
