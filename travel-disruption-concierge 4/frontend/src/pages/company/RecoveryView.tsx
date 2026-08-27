import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";

import {
  ApprovalNotice,
  DisruptionAlert,
  EscalationNotice,
  OfferStrip,
  PartialFailure,
  RecoveryConfirmation,
  Timeline,
} from "../../components/recovery";
import { Badge, Empty, ErrorNote, Eyebrow, Loading, Section, runTone } from "../../components/primitives";
import { useEventStream } from "../../hooks/useEventStream";
import { api } from "../../lib/api";
import { clock, titleise } from "../../lib/format";
import type { LiveEvent, OfferRecord, Run, Trip } from "../../types";

export default function RecoveryView() {
  const { code = "", runId } = useParams();
  const [trip, setTrip] = useState<Trip | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [offers, setOffers] = useState<{
    top: OfferRecord[];
    valid: OfferRecord[];
    rejected: OfferRecord[];
    counts: { searched: number; valid: number; rejected: number };
  } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<"approve" | "hotel" | "start" | null>(null);
  const [feed, setFeed] = useState<LiveEvent[]>([]);
  const feedRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try {
      const t = await api.trip(code);
      setTrip(t);
      const targetId = runId ?? t.latest_run?.id;
      if (!targetId) {
        setRun(null);
        setOffers(null);
        return;
      }
      const [r, o] = await Promise.all([api.run(targetId), api.offers(targetId)]);
      setRun(r);
      setOffers({ top: o.top, valid: o.valid, rejected: o.rejected, counts: o.counts });
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  }, [code, runId]);

  useEffect(() => {
    load();
  }, [load]);

  const onEvent = useCallback(
    (event: LiveEvent) => {
      if (!event.replayed) setFeed((current) => [...current, event].slice(-120));
      load();
    },
    [load],
  );

  const { status } = useEventStream(code, onEvent);

  useEffect(() => {
    feedRef.current?.scrollTo({ top: feedRef.current.scrollHeight, behavior: "smooth" });
  }, [feed.length]);

  const disruption = useMemo(
    () => trip?.disruptions?.find((d) => d.id === run?.disruption_event_id) ?? trip?.disruptions?.[0],
    [trip, run],
  );

  // Ops can start a held recovery for the traveller — typically after a phone call.
  const startForTraveller = async () => {
    if (!run) return;
    setBusy("start");
    try {
      await api.startRecovery(run.id);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const approve = async () => {
    if (!run) return;
    setBusy("approve");
    try {
      await api.approve(run.id, "approved from the ops console");
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const retryHotel = async () => {
    if (!run) return;
    setBusy("hotel");
    try {
      await api.retryHotel(run.id);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  if (error) return <ErrorNote message={error} />;
  if (!trip) return <Loading label="Loading recovery" />;

  if (!run) {
    return (
      <Empty
        title="No recovery has run for this trip"
        body="Everything on this itinerary is currently legal. Trigger a scenario from the demo controls to watch the engine work."
        action={
          <Link className="btn-primary" to="/company/simulator">
            Open demo controls
          </Link>
        }
      />
    );
  }

  const steps = run.steps ?? [];
  const finished = ["COMPLETED", "PARTIAL_SUCCESS", "FAILED", "FAILED_NO_OPTIONS"].includes(run.state);

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Eyebrow>
            {trip.code} · run {run.id.slice(0, 8)} · correlation {run.correlation_id.slice(0, 8)}
          </Eyebrow>
          <h1 className="font-display text-3xl font-bold tracking-tight">Recovery timeline</h1>
          <p className="mt-1 text-sm text-slate">
            Started {clock(run.started_at)}
            {run.ended_at && ` · finished ${clock(run.ended_at)}`}
          </p>
        </div>
        <div className="flex items-center gap-3">
          <Badge tone={runTone(run.state)}>{titleise(run.state)}</Badge>
          <span className="font-mono text-[11px] uppercase tracking-widest text-slate-muted">
            feed {status}
          </span>
        </div>
      </header>

      {disruption && !finished && <DisruptionAlert disruption={disruption} />}

      {run.state === "DETECTED" && (
        <div className="rounded-lg border-2 border-accent/30 bg-accent-soft p-5 shadow-strip">
          <Eyebrow className="text-accent/80">Held — traveller consent required</Eyebrow>
          <h2 className="mt-1 font-display text-xl font-semibold text-accent">
            Detected, nothing searched yet
          </h2>
          <p className="mt-2 max-w-prose text-sm text-ink">
            This traveller's policy asks to be consulted before anything is booked. They have been
            notified and can start the recovery themselves. Start it here only if they have asked you
            to.
          </p>
          <div className="mt-4 flex flex-wrap gap-3">
            <button className="btn-primary" onClick={startForTraveller} disabled={busy === "start"}>
              {busy === "start" ? "Starting" : "Start on traveller's behalf"}
            </button>
            <Link className="btn-ghost" to={`/trip/${trip.code}`}>
              Open traveller view
            </Link>
          </div>
        </div>
      )}

      {run.state === "AWAITING_APPROVAL" && (
        <ApprovalNotice run={run} onApprove={approve} approving={busy === "approve"} />
      )}
      {run.state === "COMPLETED" && <RecoveryConfirmation run={run} />}
      {run.state === "PARTIAL_SUCCESS" && (
        <PartialFailure run={run} onRetry={retryHotel} retrying={busy === "hotel"} />
      )}
      {(run.state === "FAILED" || run.state === "FAILED_NO_OPTIONS") && <EscalationNotice run={run} />}

      <div className="grid gap-8 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Section title="What the engine did" eyebrow={`${steps.length} steps`}>
          <Timeline steps={steps} state={run.state} />
        </Section>

        <div className="space-y-8">
          <Section
            title="Top three alternatives"
            eyebrow={
              offers
                ? `${offers.counts.searched} searched · ${offers.counts.valid} within policy`
                : "ranking"
            }
          >
            {offers && offers.top.length > 0 ? (
              <div className="space-y-2">
                {offers.top.map((record) => (
                  <OfferStrip
                    key={record.id}
                    record={record}
                    rank={record.rank}
                    selected={record.offer_id === run.selected_offer_id}
                  />
                ))}
              </div>
            ) : (
              <p className="rounded-md border border-dashed border-rule px-4 py-6 text-center text-sm text-slate">
                No candidate cleared the policy filters.
              </p>
            )}
          </Section>

          <Section title="Live event feed" eyebrow="Server-sent events">
            <div
              ref={feedRef}
              className="card max-h-72 overflow-auto px-4 py-3 font-mono text-[11px] leading-relaxed tabular"
            >
              {feed.length === 0 ? (
                <p className="text-slate-muted">Waiting for events…</p>
              ) : (
                feed.map((event, index) => (
                  <p key={`${event.ts}-${index}`} className="flex gap-3">
                    <span className="text-slate-muted">{clock(event.ts)}</span>
                    <span className="text-accent">{event.type}</span>
                    <span className="truncate text-slate">
                      {event.payload?.title ?? event.payload?.state ?? event.payload?.headline ?? ""}
                    </span>
                  </p>
                ))
              )}
            </div>
          </Section>
        </div>
      </div>

      {offers && offers.rejected.length > 0 && (
        <Section
          title="Rejected by policy"
          eyebrow={`${offers.rejected.length} candidate(s) filtered out`}
        >
          <div className="space-y-2">
            {offers.rejected.map((record) => (
              <OfferStrip key={record.id} record={record} selected={false} />
            ))}
          </div>
        </Section>
      )}

      {offers && offers.valid.length > 3 && (
        <Section title="Other options within policy" eyebrow="Ranked below the top three">
          <div className="space-y-2">
            {offers.valid.slice(3).map((record) => (
              <OfferStrip key={record.id} record={record} rank={record.rank} selected={false} />
            ))}
          </div>
        </Section>
      )}
    </div>
  );
}
