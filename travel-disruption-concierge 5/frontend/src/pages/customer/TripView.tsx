import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { BoardingPass, ConnectionNote, LegRow } from "../../components/customer/BoardingPass";
import {
  DisruptionNotice,
  EscalationCard,
  NewFlightCard,
  RebookingChoiceCards,
  RebookProgress,
} from "../../components/customer/RebookFlow";
import TripAssistant from "../../components/TripAssistant";
import TravellerNotifications from "../../components/customer/TravellerNotifications";
import { useEventStream } from "../../hooks/useEventStream";
import { api } from "../../lib/api";
import { money } from "../../lib/format";
import type { NotificationMessage, OfferRecord, Run, Trip } from "../../types";

const SETTLED = ["COMPLETED", "PARTIAL_SUCCESS"];
const FINISHED = [...SETTLED, "FAILED", "FAILED_NO_OPTIONS"];

export default function TripView() {
  const { code = "" } = useParams();
  const [trip, setTrip] = useState<Trip | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [offers, setOffers] = useState<{
    top: OfferRecord[];
    valid: OfferRecord[];
    rejected: OfferRecord[];
  } | null>(null);
  const [notifications, setNotifications] = useState<NotificationMessage[]>([]);
  const [starting, setStarting] = useState(false);
  const [bookingOfferId, setBookingOfferId] = useState("");
  const [refreshingStatus, setRefreshingStatus] = useState(false);
  const [liveStatusNote, setLiveStatusNote] = useState("");
  const [error, setError] = useState("");

  /**
   * Each fetch is independent. Previously these were chained through one
   * Promise.all, so a single failure left the whole completion view blank —
   * the flight, the booking and the ruled-out list all disappeared together.
   */
  const load = useCallback(async () => {
    let latestRunId: string | null = null;

    try {
      const t = await api.trip(code);
      setTrip(t);
      latestRunId = t.latest_run?.id ?? null;
      try {
        setNotifications(
          (await api.notifications(t.id)).filter(
            (notification) => notification.generated_by !== "chat-booking",
          ),
        );
      } catch {
        /* notifications are supplementary; keep the trip itself visible */
      }
      setError("");
    } catch (e) {
      setError((e as Error).message);
      return;
    }

    if (!latestRunId) {
      setRun(null);
      setOffers(null);
      return;
    }

    try {
      setRun(await api.run(latestRunId));
    } catch {
      /* keep whatever we already had rather than blanking the page */
    }

    try {
      const o = await api.offers(latestRunId);
      setOffers({ top: o.top, valid: o.valid, rejected: o.rejected });
    } catch {
      /* the options list is supplementary; never let it hide the outcome */
    }
  }, [code]);

  useEffect(() => {
    load();
  }, [load]);

  useEventStream(code, load);

  /**
   * Server-sent events are the fast path, but they are the first thing a proxy
   * or a corporate network breaks. While a recovery is in flight, poll as well,
   * so the traveller still sees their new flight appear.
   */
  const state = run?.state;
  useEffect(() => {
    if (!state || FINISHED.includes(state)) return;
    const timer = window.setInterval(load, 2000);
    return () => window.clearInterval(timer);
  }, [state, load]);

  const rebook = async () => {
    if (!run) return;
    setStarting(true);
    try {
      await api.startRecovery(run.id);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setStarting(false);
    }
  };

  const bookOffer = async (offerId: string) => {
    if (!run) return;
    setBookingOfferId(offerId);
    try {
      await api.approve(
        run.id,
        "selected and approved by traveller from trip view",
        "traveller",
        offerId,
      );
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBookingOfferId("");
    }
  };

  const refreshLiveStatus = async () => {
    setRefreshingStatus(true);
    setLiveStatusNote("");
    try {
      const response = await api.refreshLiveStatus(code);
      setLiveStatusNote(
        `${response.status.flight_number}: ${response.status.status.replace(/_/g, " ").toLowerCase()} · checked with Aviationstack`,
      );
      await load();
    } catch (e) {
      setLiveStatusNote(
        `Live tracking unavailable: ${e instanceof Error ? e.message : "unknown provider error"}`,
      );
    } finally {
      setRefreshingStatus(false);
    }
  };

  if (error && !trip) {
    return (
      <div className="mx-auto max-w-3xl rounded-2xl border border-signal-red/25 bg-signal-redSoft px-6 py-5">
        <p className="font-display text-sm font-semibold text-signal-red">
          We cannot load this trip
        </p>
        <p className="mt-1 font-mono text-xs text-signal-red">{error}</p>
      </div>
    );
  }

  if (!trip) {
    return <div className="mx-auto h-48 max-w-3xl animate-pulsedot rounded-2xl bg-linen shadow-pass" />;
  }

  const openDisruption = trip.disruptions?.find((d) => !d.acknowledged) ?? trip.disruptions?.[0];
  const legs = trip.flights.slice().sort((a, b) => a.sequence - b.sequence);
  const activeLegs = legs.filter((f) => f.status !== "REBOOKED");
  const replacedLegs = legs.filter((f) => f.status === "REBOOKED");

  const awaitingConsent = run?.state === "DETECTED";
  const working = run !== null && !FINISHED.includes(run.state) && run.state !== "DETECTED";
  const settled = Boolean(run && SETTLED.includes(run.state));
  const failed = run?.state === "FAILED" || run?.state === "FAILED_NO_OPTIONS";

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <Link
        to="/"
        className="inline-block font-mono text-[11px] uppercase tracking-[0.18em] text-slate-muted hover:text-accent"
      >
        ← All trips
      </Link>

      <BoardingPass trip={trip} compact />

      <section className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-rule bg-white px-5 py-4 shadow-pass">
        <div>
          <p className="font-display text-sm font-semibold">Live flight tracking</p>
          <p className="mt-0.5 text-xs text-slate-muted">
            Manual Aviationstack check. Each refresh uses one API request.
          </p>
          {liveStatusNote && <p className="mt-2 text-xs text-slate">{liveStatusNote}</p>}
        </div>
        <button
          type="button"
          onClick={() => void refreshLiveStatus()}
          disabled={refreshingStatus}
          className="btn-primary disabled:cursor-not-allowed disabled:opacity-50"
        >
          {refreshingStatus ? "Checking live status…" : "Refresh live status"}
        </button>
      </section>

      <TravellerNotifications notifications={notifications} />

      {error && trip && (
        <p className="rounded-xl border border-signal-amber/30 bg-signal-amberSoft px-4 py-2 font-mono text-xs text-signal-amber">
          Some details may be out of date: {error}
        </p>
      )}

      {openDisruption && !settled && !failed && (
        <DisruptionNotice
          disruption={openDisruption}
          onRebook={rebook}
          starting={starting || working}
          awaitingConsent={Boolean(awaitingConsent)}
        />
      )}

      {run && (working || settled || failed) && <RebookProgress run={run} />}

      {run?.state === "AWAITING_APPROVAL" && (
        <>
          {run.failure_reason && (
            <p className="rounded-xl border border-signal-amber/30 bg-signal-amberSoft px-4 py-3 text-sm text-slate">
              {run.failure_reason} Your other options are still available.
            </p>
          )}
          <RebookingChoiceCards
            options={offers?.top ?? []}
            policy={trip.policy!}
            bookingOfferId={bookingOfferId}
            onBook={bookOffer}
          />
        </>
      )}

      {settled && run && <NewFlightCard run={run} trip={trip} />}
      {failed && run && <EscalationCard run={run} />}

      <section className="rounded-2xl bg-linen px-6 py-6 shadow-pass sm:px-8">
        <div className="mb-5 flex items-baseline justify-between gap-4">
          <h2 className="font-display text-xl font-semibold tracking-tight">Your journey</h2>
          {settled && (
            <span className="font-mono text-[11px] uppercase tracking-[0.16em] text-signal-green">
              updated
            </span>
          )}
        </div>

        {activeLegs.map((flight) => {
          const connection = trip.connections?.find((c) => c.inbound === flight.label);
          return (
            <div key={flight.id}>
              <LegRow flight={flight} />
              {connection && (
                <ConnectionNote
                  airport={connection.airport}
                  minutes={connection.available_minutes}
                  ok={connection.feasible}
                />
              )}
            </div>
          );
        })}

        {replacedLegs.length > 0 && (
          <details className="mt-2 border-t border-dashed border-rule pt-4">
            <summary className="cursor-pointer font-mono text-[11px] uppercase tracking-[0.16em] text-slate-muted">
              Flights we replaced ({replacedLegs.length})
            </summary>
            <div className="mt-4">
              {replacedLegs.map((flight) => (
                <LegRow key={flight.id} flight={flight} />
              ))}
            </div>
          </details>
        )}
      </section>

      {trip.hotels.length > 0 && (
        <section className="rounded-2xl bg-linen px-6 py-6 shadow-pass sm:px-8">
          <h2 className="mb-4 font-display text-xl font-semibold tracking-tight">Where you stay</h2>
          {trip.hotels.map((hotel) => (
            <div key={hotel.id}>
              <div className="flex flex-wrap items-baseline justify-between gap-3">
                <div>
                  <p className="font-display text-base font-semibold">{hotel.hotel_name}</p>
                  <p className="text-sm text-slate">
                    {hotel.city} · {hotel.check_in} to {hotel.check_out}
                  </p>
                </div>
                <p
                  className={`font-mono text-xs uppercase tracking-wider ${
                    hotel.status === "UPDATE_FAILED" ? "text-signal-red" : "text-signal-green"
                  }`}
                >
                  {hotel.status === "MODIFIED" ? "late arrival noted" : hotel.status.toLowerCase()}
                </p>
              </div>
              {hotel.last_note && (
                <p className="mt-2 rounded-lg bg-sand px-3 py-2 text-xs text-slate">
                  {hotel.last_note}
                </p>
              )}
            </div>
          ))}
        </section>
      )}

      {trip.policy && (
        <section className="rounded-2xl border border-rule bg-sand px-6 py-5">
          <div className="flex flex-wrap items-baseline justify-between gap-3">
            <h2 className="font-display text-base font-semibold">Your rules</h2>
            <span className="font-mono text-[11px] uppercase tracking-[0.16em] text-slate-muted">
              Edit in your profile
            </span>
          </div>
          <p className="mt-1 text-xs text-slate">
            These decide what we will and will not book on your behalf. Open the profile icon, top
            right, to change them.
          </p>
          <div className="mt-4 grid gap-x-8 gap-y-2 sm:grid-cols-2">
            {[
              ["Most you will pay", money(trip.policy.max_price, trip.policy.currency)],
              [
                "Book without asking, up to",
                money(trip.policy.auto_rebook_max_price, trip.policy.currency),
              ],
              ["Cabin, at least", trip.policy.min_cabin.replace("_", " ").toLowerCase()],
              ["Stops, at most", String(trip.policy.max_stops)],
              ["Airlines you prefer", trip.policy.preferred_airlines.join(", ") || "no preference"],
              [
                "Ask before booking",
                trip.policy.require_traveller_consent ? "yes" : "no, just sort it out",
              ],
            ].map(([k, v]) => (
              <div
                key={k}
                className="flex items-baseline justify-between gap-3 border-b border-rule/60 py-1.5"
              >
                <span className="text-xs text-slate">{k}</span>
                <span className="font-mono text-sm tabular">{v}</span>
              </div>
            ))}
          </div>
        </section>
      )}

      <TripAssistant trips={[trip]} />
    </div>
  );
}
