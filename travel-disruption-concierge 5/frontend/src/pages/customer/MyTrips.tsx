import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { BoardingPass, toneForTrip } from "../../components/customer/BoardingPass";
import TripAssistant from "../../components/TripAssistant";
import TravellerNotifications from "../../components/customer/TravellerNotifications";
import { useEventStream } from "../../hooks/useEventStream";
import { api } from "../../lib/api";
import { DEFAULT_TRIP } from "../../lib/trip-context";
import type { NotificationMessage, Trip } from "../../types";

export default function MyTrips() {
  const [trips, setTrips] = useState<Trip[] | null>(null);
  const [error, setError] = useState("");
  const [latestBookingNotice, setLatestBookingNotice] = useState<NotificationMessage[]>([]);
  const navigate = useNavigate();

  const load = useCallback(() => {
    Promise.all([api.trips(), api.notifications()])
      .then(([t, notifications]) => {
        setTrips(t);
        setLatestBookingNotice(
          notifications.filter((note) => note.generated_by === "chat-booking").slice(0, 1),
        );
        setError("");
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  useEffect(load, [load]);
  useEffect(() => {
    window.addEventListener("tdc:trip-booked", load);
    return () => window.removeEventListener("tdc:trip-booked", load);
  }, [load]);
  useEventStream(DEFAULT_TRIP, load);

  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  const name = trips?.[0]?.traveller.full_name.split(" ")[0] ?? "there";
  const needsAttention = (trips ?? []).filter((t) => toneForTrip(t) === "broken");

  return (
    <div className="mx-auto max-w-4xl">
      <header className="pt-4">
        <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-slate-muted">
          {new Date().toLocaleDateString("en-GB", {
            weekday: "long",
            day: "numeric",
            month: "long",
          })}
        </p>
        <h1 className="mt-2 font-display text-4xl font-bold tracking-tight sm:text-5xl">
          {greeting}, {name}.
        </h1>
        <p className="mt-3 max-w-prose text-[15px] leading-relaxed text-slate">
          {needsAttention.length > 0
            ? "One of your trips needs a decision. We have already worked out the options."
            : "Everything is running to plan. We are watching your flights and will tell you the moment anything changes."}
        </p>
        <button
          type="button"
          onClick={() =>
            window.dispatchEvent(
              new CustomEvent("tdc:open-assistant", { detail: { mode: "booking" } }),
            )
          }
          className="btn-primary mt-6"
        >
          Book a trip with AI
        </button>
      </header>

      {error && (
        <div className="mt-8 rounded-2xl border border-signal-red/25 bg-signal-redSoft px-6 py-5">
          <p className="font-display text-sm font-semibold text-signal-red">
            We cannot reach your bookings right now
          </p>
          <p className="mt-1 font-mono text-xs text-signal-red">{error}</p>
        </div>
      )}

      {!trips && !error && (
        <div className="mt-10 space-y-4">
          {[0, 1].map((i) => (
            <div key={i} className="h-40 animate-pulsedot rounded-2xl bg-linen shadow-pass" />
          ))}
        </div>
      )}

      {latestBookingNotice.length > 0 && (
        <div className="mt-8">
          <TravellerNotifications notifications={latestBookingNotice} />
        </div>
      )}

      {trips && trips.length === 0 && (
        <div className="mt-10 rounded-2xl bg-linen px-8 py-12 text-center shadow-pass">
          <p className="font-display text-lg font-semibold">No trips yet</p>
          <p className="mt-1 text-sm text-slate">
            When you book something, it will appear here and we will start watching it.
          </p>
        </div>
      )}

      {trips && trips.length > 0 && (
        <>
          <section className="mt-10">
            <h2 className="mb-4 font-mono text-[11px] uppercase tracking-[0.18em] text-slate-muted">
              Upcoming · {trips.length}
            </h2>
            <div className="space-y-5">
              {trips.map((trip) => (
                <BoardingPass
                  key={trip.id}
                  trip={trip}
                  onOpen={() => navigate(`/trip/${trip.code}`)}
                />
              ))}
            </div>
          </section>

          <section className="mt-12 rounded-2xl border border-rule bg-sand px-6 py-5">
            <h2 className="font-display text-base font-semibold">
              How we look after these trips
            </h2>
            <div className="mt-4 grid gap-5 sm:grid-cols-3">
              {[
                [
                  "We watch every leg",
                  "Live flight status is checked against your connections, not just against the timetable.",
                ],
                [
                  "We check your rules first",
                  "Budget, cabin, airlines, stops and layovers — all set by you, applied before anything is booked.",
                ],
                [
                  "You stay in control",
                  "Nothing above your limit is booked without asking, and you can always see what we ruled out.",
                ],
              ].map(([title, body]) => (
                <div key={title}>
                  <p className="font-display text-sm font-semibold">{title}</p>
                  <p className="mt-1 text-xs leading-relaxed text-slate">{body}</p>
                </div>
              ))}
            </div>
          </section>
        </>
      )}

      {trips && trips.length > 0 && <TripAssistant trips={trips} />}
    </div>
  );
}
