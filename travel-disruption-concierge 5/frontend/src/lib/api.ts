import type {
  AuditEntry,
  BusinessMetrics,
  DemoConfig,
  Metrics,
  NotificationMessage,
  OfferRecord,
  Policy,
  Run,
  Scenario,
  ScenarioExecution,
  Trip,
  ChatMessage,
  ChatSession,
  TravellerProfile,
} from "../types";

const BASE = import.meta.env.VITE_API_BASE ?? "";
let travellerScope = "";

export function setApiTravellerScope(id: string) {
  travellerScope = id;
}

function scoped(path: string) {
  if (!travellerScope) return path;
  return `${path}${path.includes("?") ? "&" : "?"}traveller_id=${encodeURIComponent(travellerScope)}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      if (body?.detail) detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* response had no JSON body */
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export const api = {
  health: () => request<Record<string, unknown>>("/api/health"),

  travellers: () =>
    request<{ travellers: TravellerProfile[] }>("/api/trips/profiles/list").then(
      (r) => r.travellers,
    ),
  trips: () => request<{ trips: Trip[] }>(scoped("/api/trips")).then((r) => r.trips),
  trip: (code: string) => request<Trip>(`/api/trips/${code}`),
  refreshLiveStatus: (code: string, flightNumber?: string) =>
    request<{
      source: string;
      live: boolean;
      status: {
        flight_number: string;
        status: string;
        delay_minutes: number;
      };
      outcome: Record<string, unknown>;
    }>(
      `/api/external/trips/${code}/refresh-status${
        flightNumber ? `?flight_number=${encodeURIComponent(flightNumber)}` : ""
      }`,
      { method: "POST" },
    ),
  externalProviders: () =>
    request<{
      status: {
        configured: boolean;
        provider: string;
        calls_this_month: number;
        monthly_limit: number;
      };
    }>("/api/external/providers"),

  saveTraveller: (
    code: string,
    patch: { full_name?: string; email?: string; phone?: string },
  ) =>
    request<{
      id: string;
      full_name: string;
      email: string;
      phone: string;
      loyalty_tier: string;
    }>(`/api/trips/${code}/traveller`, { method: "PUT", body: JSON.stringify(patch) }),

  policy: (code: string) => request<Policy>(`/api/policy/${code}`),
  savePolicy: (code: string, patch: Partial<Policy>) =>
    request<Policy>(`/api/policy/${code}`, { method: "PUT", body: JSON.stringify(patch) }),

  run: (id: string) => request<Run>(`/api/recovery/runs/${id}`),
  runs: (tripId?: string) =>
    request<{ runs: Run[] }>(`/api/recovery/runs${tripId ? `?trip_id=${tripId}` : ""}`).then(
      (r) => r.runs,
    ),
  offers: (id: string) =>
    request<{
      run_id: string;
      selected_offer_id: string | null;
      counts: { searched: number; valid: number; rejected: number };
      top: OfferRecord[];
      valid: OfferRecord[];
      rejected: OfferRecord[];
    }>(`/api/recovery/runs/${id}/offers`),
  startRecovery: (id: string) =>
    request<{ run_id: string; started: boolean }>(`/api/recovery/runs/${id}/start`, {
      method: "POST",
    }),
  approve: (id: string, note = "", approvedBy = "ops-desk", offerId?: string) =>
    request<{ run_id: string }>(`/api/recovery/runs/${id}/approve`, {
      method: "POST",
      body: JSON.stringify({ approved_by: approvedBy, note, offer_id: offerId }),
    }),
  retryHotel: (id: string) =>
    request<{ run_id: string }>(`/api/recovery/runs/${id}/retry-hotel`, { method: "POST" }),

  metrics: () => request<Metrics>(scoped("/api/metrics")),
  businessMetrics: (days = 14) =>
    request<BusinessMetrics>(scoped(`/api/metrics/business?days=${days}`)),
  audit: (params: { trip_id?: string; run_id?: string; action?: string; limit?: number } = {}) => {
    const query = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== undefined && v !== "") as [string, string][],
    );
    return request<{ entries: AuditEntry[] }>(scoped(`/api/audit?${query}`)).then((r) => r.entries);
  },
  notifications: (tripId?: string) =>
    request<{ notifications: NotificationMessage[] }>(
      scoped(`/api/notifications${tripId ? `?trip_id=${tripId}` : ""}`),
    ).then((r) => r.notifications),

  scenarios: () =>
    request<{ scenarios: Scenario[]; config: DemoConfig; default_trip: string }>(
      "/api/demo/scenarios",
    ),
  scenarioHistory: (limit = 100) =>
    request<{ history: ScenarioExecution[] }>(scoped(`/api/demo/history?limit=${limit}`)).then(
      (response) => response.history,
    ),
  runScenario: (key: string, tripCode: string, replayDuplicate = false) =>
    request<Record<string, any>>(`/api/demo/scenario/${key}`, {
      method: "POST",
      body: JSON.stringify({ trip_code: tripCode, replay_duplicate: replayDuplicate }),
    }),
  demoConfig: () => request<DemoConfig>("/api/demo/config"),
  saveDemoConfig: (patch: Partial<DemoConfig>) =>
    request<DemoConfig>("/api/demo/config", { method: "PUT", body: JSON.stringify(patch) }),
  reset: () => request<{ reset: boolean; trip: Trip }>("/api/demo/reset", { method: "POST" }),

  createChatSession: (tripCode: string) =>
    request<ChatSession>("/api/chat/sessions", {
      method: "POST",
      body: JSON.stringify({ trip_code: tripCode }),
    }),
  chatSession: (id: string) => request<ChatSession>(`/api/chat/sessions/${id}`),
  sendChatMessage: (id: string, message: string) =>
    request<{
      session_id: string;
      user_message: ChatMessage;
      assistant_message: ChatMessage;
    }>(`/api/chat/sessions/${id}/messages`, {
      method: "POST",
      body: JSON.stringify({ message }),
    }),
  selectChatBookingOffer: (id: string, offerId: string) =>
    request<{ session_id: string; assistant_message: ChatMessage }>(
      `/api/chat/sessions/${id}/booking/select`,
      { method: "POST", body: JSON.stringify({ offer_id: offerId }) },
    ),
  startChatBooking: (id: string) =>
    request<{ session_id: string; assistant_message: ChatMessage }>(
      `/api/chat/sessions/${id}/booking/start`,
      { method: "POST" },
    ),
  confirmChatBooking: (id: string) =>
    request<{ session_id: string; assistant_message: ChatMessage }>(
      `/api/chat/sessions/${id}/booking/confirm`,
      { method: "POST" },
    ),

  sendStatus: (payload: {
    trip_code: string;
    flight_number: string;
    status?: string;
    estimated_departure?: string;
    estimated_arrival?: string;
    source?: string;
  }) =>
    request<Record<string, any>>("/api/events/flight-status", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};

export const streamUrl = (tripCode: string) => `${BASE}/api/stream/${tripCode}?replay=60`;
