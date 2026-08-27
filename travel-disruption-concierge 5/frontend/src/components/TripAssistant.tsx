import { FormEvent, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import { api } from "../lib/api";
import type { ChatBooking, ChatMessage, Trip } from "../types";
import { Badge, Eyebrow } from "./primitives";

const SUGGESTIONS = [
  "Book me a direct flight from DEL to LHR tomorrow",
  "Why is my trip disrupted?",
  "What is my current itinerary?",
  "Which rebooking option is recommended?",
  "What is my booking status?",
  "What happened to my hotel?",
];

export default function TripAssistant({ trips }: { trips: Trip[] }) {
  const [open, setOpen] = useState(false);
  const [tripCode, setTripCode] = useState(trips[0]?.code ?? "");
  const [sessionId, setSessionId] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [bookingState, setBookingState] = useState("IDLE");
  const endRef = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();

  useEffect(() => {
    setSessionId("");
    setMessages([]);
    setError("");
    setBookingState("IDLE");
    if (!tripCode) return;
    const remembered = window.localStorage.getItem(`tdc-chat-session:${tripCode}`);
    if (!remembered) return;
    api
      .chatSession(remembered)
      .then((session) => {
        setSessionId(session.id);
        setMessages(session.messages);
        setBookingState(session.booking?.state ?? "IDLE");
      })
      .catch(() => window.localStorage.removeItem(`tdc-chat-session:${tripCode}`));
  }, [tripCode]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, busy]);

  const ensureSession = async () => {
    if (sessionId) return sessionId;
    const session = await api.createChatSession(tripCode);
    setSessionId(session.id);
    setBookingState(session.booking?.state ?? "IDLE");
    window.localStorage.setItem(`tdc-chat-session:${tripCode}`, session.id);
    return session.id;
  };

  const ask = async (question: string) => {
    const clean = question.trim();
    if (!clean || busy || !tripCode) return;
    setBusy(true);
    setError("");
    setDraft("");
    const optimistic: ChatMessage = {
      id: `local-${Date.now()}`,
      role: "user",
      content: clean,
      provider: "",
      model: "",
      used_fallback: false,
      tool_name: "",
      tool_result: {},
      sources: [],
      suggested_actions: [],
      latency_ms: 0,
      created_at: new Date().toISOString(),
    };
    setMessages((current) => [...current, optimistic]);
    try {
      const id = await ensureSession();
      const response = await api.sendChatMessage(id, clean);
      setMessages((current) => [
        ...current.filter((message) => message.id !== optimistic.id),
        response.user_message,
        response.assistant_message,
      ]);
      setBookingState(response.assistant_message.tool_result?.booking?.state ?? bookingState);
    } catch (caught) {
      setMessages((current) => current.filter((message) => message.id !== optimistic.id));
      setError(caught instanceof Error ? caught.message : "The trip assistant is unavailable.");
    } finally {
      setBusy(false);
    }
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    void ask(draft);
  };

  const handleAction = (action: string) => {
    if (action === "OPEN_RECOVERY") navigate(`/company/trips/${tripCode}/recovery`);
    if (action === "OPEN_TRIP") navigate(`/trip/${tripCode}`);
  };

  const openBookingConversation = async () => {
    setOpen(true);
    if (busy || bookingState !== "IDLE") return;
    setBusy(true);
    setError("");
    try {
      const id = await ensureSession();
      const response = await api.startChatBooking(id);
      setMessages((current) => [...current, response.assistant_message]);
      setBookingState(response.assistant_message.tool_result?.booking?.state ?? "COLLECTING_DETAILS");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The booking assistant is unavailable.");
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    const listener = (event: Event) => {
      const mode = (event as CustomEvent<{ mode?: string }>).detail?.mode;
      if (mode === "booking") void openBookingConversation();
      else setOpen(true);
    };
    window.addEventListener("tdc:open-assistant", listener);
    return () => window.removeEventListener("tdc:open-assistant", listener);
  });

  const bookingAction = async (action: "select" | "confirm", offerId = "") => {
    if (!sessionId || busy) return;
    setBusy(true);
    setError("");
    try {
      const response =
        action === "select"
          ? await api.selectChatBookingOffer(sessionId, offerId)
          : await api.confirmChatBooking(sessionId);
      setMessages((current) => [...current, response.assistant_message]);
      const nextState = response.assistant_message.tool_result?.booking?.state ?? bookingState;
      setBookingState(nextState);
      if (nextState === "CONFIRMED") {
        window.dispatchEvent(new CustomEvent("tdc:trip-booked"));
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The booking action could not be completed.");
    } finally {
      setBusy(false);
    }
  };

  const BookingPanel = ({ booking }: { booking?: ChatBooking }) => {
    if (!booking) return null;
    if (booking.state === "CONFIRMED" && booking.result.offer) {
      const isDemo = booking.result.booking_mode === "demo";
      return (
        <div className="mt-3 rounded-md border border-emerald-300 bg-emerald-50 p-3">
          <p className="text-xs font-bold text-emerald-800">
            {isDemo ? "Demo booking saved" : "Booking confirmed"}
          </p>
          <p className="mt-1 font-mono text-xs">{booking.result.provider_ref}</p>
          <p className="mt-1 text-xs">
            {booking.result.offer.segments.map((segment) => segment.flight_number).join(" → ")} ·{" "}
            {booking.result.currency} {booking.result.price?.toLocaleString()}
          </p>
          {isDemo && (
            <p className="mt-2 text-[10px] text-emerald-800">
              The flight and price came from live search. No real airline ticket was issued.
            </p>
          )}
        </div>
      );
    }
    if (booking.state === "AWAITING_CONFIRMATION") {
      const selected = booking.options.find(
        (option) => option.offer.offer_id === booking.selected_offer_id,
      );
      if (!selected) return null;
      return (
        <div className="mt-3 rounded-md border-2 border-accent bg-white p-3">
          <p className="text-xs font-bold">Final confirmation</p>
          <p className="mt-1 text-xs">
            {selected.offer.segments.map((segment) => segment.flight_number).join(" → ")} ·{" "}
            {selected.offer.currency} {selected.offer.price.toLocaleString()}
          </p>
          <p className="mt-1 text-[10px] text-slate-muted">
            {selected.offer.provider === "rapidapi-sky-scrapper"
              ? "Live search result. Confirmation saves a demo booking; it does not issue an airline ticket."
              : "Availability and price will be checked again before booking."}
          </p>
          <button
            type="button"
            disabled={busy}
            onClick={() => void bookingAction("confirm")}
            className="btn-primary mt-3 w-full disabled:opacity-50"
          >
            {selected.offer.provider === "rapidapi-sky-scrapper"
              ? "Save demo booking"
              : "Confirm and book"}
          </button>
        </div>
      );
    }
    if (booking.state !== "OPTIONS_PRESENTED") return null;
    return (
      <div className="mt-3 space-y-3">
        {booking.options.map((option) => (
          <div
            key={option.offer.offer_id}
            className={`rounded-md border bg-white p-3 ${
              option.recommended ? "border-accent ring-1 ring-accent/20" : "border-rule"
            }`}
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <p className="font-display text-sm font-semibold">
                  {option.offer.segments.map((segment) => segment.flight_number).join(" → ")}
                </p>
                <p className="text-[10px] text-slate-muted">
                  {option.offer.origin}–{option.offer.destination} · {option.offer.stops} stop
                  {option.offer.stops === 1 ? "" : "s"} · {Math.floor(option.offer.duration_minutes / 60)}h{" "}
                  {option.offer.duration_minutes % 60}m
                </p>
              </div>
              {option.recommended && <Badge tone="green">Recommended</Badge>}
            </div>
            <p className="mt-2 text-base font-bold">
              {option.offer.currency} {option.offer.price.toLocaleString()}
            </p>
            <p className="mt-1 text-[10px] font-semibold text-slate-muted">
              {option.offer.provider === "rapidapi-sky-scrapper"
                ? "Live result · Sky Scrapper"
                : "Demo inventory"}
            </p>
            <div className="mt-2 flex flex-wrap gap-1">
              {option.strengths.map((strength) => (
                <span key={strength} className="rounded-full bg-accent-soft px-2 py-1 text-[10px] text-accent">
                  {strength}
                </span>
              ))}
            </div>
            <ul className="mt-2 space-y-1 text-[10px] text-slate">
              {option.policy_checks.map((check) => (
                <li key={check.label}>✓ {check.label}: {check.detail}</li>
              ))}
            </ul>
            {option.agent_advice?.advantages?.length ? (
              <div className="mt-2 border-t border-rule pt-2 text-[10px] text-slate">
                <p className="font-semibold">Why the AI ranked it here</p>
                {option.agent_advice.advantages.slice(0, 2).map((item) => (
                  <p key={item} className="mt-1">• {item}</p>
                ))}
                {option.agent_advice.tradeoffs?.slice(0, 1).map((item) => (
                  <p key={item} className="mt-1 text-amber-700">Trade-off: {item}</p>
                ))}
              </div>
            ) : null}
            <button
              type="button"
              disabled={busy}
              onClick={() => void bookingAction("select", option.offer.offer_id)}
              className="mt-3 w-full rounded border border-accent px-3 py-2 text-xs font-semibold text-accent hover:bg-accent-soft disabled:opacity-50"
            >
              Select this flight
            </button>
          </div>
        ))}
      </div>
    );
  };

  return (
    <>
      {!open && (
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="fixed bottom-5 right-5 z-50 flex items-center gap-3 rounded-full bg-ink px-5 py-3 text-white shadow-lift transition hover:bg-accent sm:bottom-7 sm:right-7"
          aria-label="Open Trip Assistant"
        >
          <span className="flex h-7 w-7 items-center justify-center rounded-full bg-white/15 text-sm">
            ✦
          </span>
          <span className="font-display text-sm font-semibold">Ask about this trip</span>
        </button>
      )}

      {open && (
    <section
      className="fixed bottom-3 right-3 z-50 flex max-h-[calc(100vh-1.5rem)] w-[calc(100vw-1.5rem)] max-w-[27rem] flex-col overflow-hidden rounded-xl border border-rule bg-white shadow-lift sm:bottom-6 sm:right-6 sm:max-h-[44rem]"
      aria-label="Trip Assistant"
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-rule bg-ink px-5 py-4 text-white">
        <div>
          <Eyebrow>Gemini · verified trip data</Eyebrow>
          <h2 className="font-display text-lg font-semibold">Trip Assistant</h2>
          <p className="mt-1 text-xs text-white/65">
            Ask about the itinerary, disruption, options, booking or hotel.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {trips.length > 1 && (
            <label className="text-xs text-white/70">
              <span className="sr-only">Choose trip</span>
              <select
                value={tripCode}
                onChange={(event) => setTripCode(event.target.value)}
                className="max-w-44 rounded border border-white/20 bg-white/10 px-2 py-2 font-mono text-xs text-white outline-none"
              >
                {trips.map((trip) => (
                  <option key={trip.id} value={trip.code} className="text-ink">
                    {trip.code} · {trip.origin}–{trip.destination}
                  </option>
                ))}
              </select>
            </label>
          )}
          <button
            type="button"
            onClick={() => setOpen(false)}
            className="flex h-8 w-8 items-center justify-center rounded-full border border-white/20 text-lg text-white/75 hover:bg-white/10 hover:text-white"
            aria-label="Close Trip Assistant"
          >
            ×
          </button>
        </div>
      </div>

      <div className="flex min-h-0 flex-1 flex-col">
        <div className="border-b border-rule bg-strip px-4 py-3">
          <Eyebrow>Common questions</Eyebrow>
          <div className="mt-2 flex gap-2 overflow-x-auto pb-1">
            {SUGGESTIONS.map((suggestion) => (
              <button
                key={suggestion}
                type="button"
                disabled={busy}
                onClick={() => void ask(suggestion)}
                className="shrink-0 rounded-full border border-rule bg-white px-3 py-1.5 text-left text-[11px] text-slate transition hover:border-accent/40 hover:text-accent disabled:opacity-50"
              >
                {suggestion}
              </button>
            ))}
          </div>
        </div>

        <div className="flex min-h-0 flex-col">
          <div className="h-[19rem] space-y-4 overflow-y-auto p-4 sm:h-[24rem]">
            {messages.length === 0 && (
              <div className="flex h-full items-center justify-center text-center">
                <div>
                  <p className="font-display text-base font-semibold">What would you like to know?</p>
                  <p className="mt-1 max-w-md text-xs leading-relaxed text-slate-muted">
                    Answers are generated from current backend records, not from remembered chat text.
                  </p>
                </div>
              </div>
            )}
            {messages.map((message) => (
              <div
                key={message.id}
                className={`flex ${message.role === "user" ? "justify-end" : "justify-start"}`}
              >
                <div
                  className={`max-w-[85%] rounded-lg px-4 py-3 text-sm leading-relaxed ${
                    message.role === "user"
                      ? "bg-accent text-white"
                      : "border border-rule bg-strip text-ink"
                  }`}
                >
                  <p className="whitespace-pre-wrap">{message.content}</p>
                  {message.role === "assistant" && (
                    <BookingPanel booking={message.tool_result?.booking} />
                  )}
                  {message.role === "assistant" && (
                    <>
                      <div className="mt-2 flex flex-wrap items-center gap-2">
                        <Badge tone={message.used_fallback ? "amber" : "green"}>
                          {message.used_fallback ? "Template fallback" : message.model || "Verified"}
                        </Badge>
                        {message.tool_name && (
                          <span className="font-mono text-[10px] text-slate-muted">
                            {message.tool_name.replace(/_/g, " ")}
                          </span>
                        )}
                      </div>
                      {message.sources.length > 0 && (
                        <p className="mt-2 text-[10px] text-slate-muted">
                          Source: {message.sources.map((source) => source.label).join(" · ")}
                        </p>
                      )}
                      {message.suggested_actions.length > 0 && (
                        <div className="mt-3 flex flex-wrap gap-2">
                          {message.suggested_actions.map((action) => (
                            <button
                              key={`${message.id}-${action.action}`}
                              type="button"
                              onClick={() => handleAction(action.action)}
                              className="rounded border border-accent/30 bg-white px-2.5 py-1.5 text-[11px] font-semibold text-accent hover:bg-accent-soft"
                            >
                              {action.label} →
                            </button>
                          ))}
                        </div>
                      )}
                    </>
                  )}
                </div>
              </div>
            ))}
            {busy && (
              <div className="flex justify-start">
                <div className="rounded-lg border border-rule bg-strip px-4 py-3 text-xs text-slate-muted">
                  Checking the latest trip records…
                </div>
              </div>
            )}
            <div ref={endRef} />
          </div>

          <form onSubmit={submit} className="mt-auto border-t border-rule p-4">
            {error && <p className="mb-2 text-xs text-signal-red">{error}</p>}
            <div className="flex gap-2">
              <input
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                maxLength={1000}
                disabled={busy || !tripCode}
                placeholder="Ask about this trip…"
                aria-label="Ask the trip assistant"
                className="min-w-0 flex-1 rounded-md border border-rule bg-white px-3 py-2.5 text-sm outline-none transition focus:border-accent"
              />
              <button
                type="submit"
                disabled={busy || !draft.trim()}
                className="btn-primary disabled:cursor-not-allowed disabled:opacity-50"
              >
                Send
              </button>
            </div>
            <p className="mt-2 text-[10px] text-slate-muted">
              New bookings require your explicit confirmation. Disruption recovery remains separate.
            </p>
          </form>
        </div>
      </div>
    </section>
      )}
    </>
  );
}
