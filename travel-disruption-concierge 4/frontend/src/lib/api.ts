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
  Trip,
} from "../types";

const BASE = import.meta.env.VITE_API_BASE ?? "";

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

  trips: () => request<{ trips: Trip[] }>("/api/trips").then((r) => r.trips),
  trip: (code: string) => request<Trip>(`/api/trips/${code}`),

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
  approve: (id: string, note = "") =>
    request<{ run_id: string }>(`/api/recovery/runs/${id}/approve`, {
      method: "POST",
      body: JSON.stringify({ approved_by: "ops-desk", note }),
    }),
  retryHotel: (id: string) =>
    request<{ run_id: string }>(`/api/recovery/runs/${id}/retry-hotel`, { method: "POST" }),

  metrics: () => request<Metrics>("/api/metrics"),
  businessMetrics: (days = 14) =>
    request<BusinessMetrics>(`/api/metrics/business?days=${days}`),
  audit: (params: { trip_id?: string; run_id?: string; action?: string; limit?: number } = {}) => {
    const query = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== undefined && v !== "") as [string, string][],
    );
    return request<{ entries: AuditEntry[] }>(`/api/audit?${query}`).then((r) => r.entries);
  },
  notifications: (tripId?: string) =>
    request<{ notifications: NotificationMessage[] }>(
      `/api/notifications${tripId ? `?trip_id=${tripId}` : ""}`,
    ).then((r) => r.notifications),

  scenarios: () =>
    request<{ scenarios: Scenario[]; config: DemoConfig; default_trip: string }>(
      "/api/demo/scenarios",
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
