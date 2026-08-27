export type RunState =
  | "DETECTED"
  | "SEARCHING"
  | "FILTERING"
  | "RANKING"
  | "REVALIDATING"
  | "AWAITING_APPROVAL"
  | "BOOKING"
  | "BOOKED"
  | "UPDATING_HOTEL"
  | "NOTIFYING"
  | "COMPLETED"
  | "PARTIAL_SUCCESS"
  | "FAILED_NO_OPTIONS"
  | "FAILED";

export type StepStatus = "RUNNING" | "OK" | "WARN" | "FAILED" | "SKIPPED";

export interface Flight {
  id: string;
  sequence: number;
  carrier: string;
  flight_number: string;
  label: string;
  origin: string;
  destination: string;
  origin_terminal: string;
  destination_terminal: string;
  origin_tz: string;
  destination_tz: string;
  scheduled_departure: string;
  scheduled_arrival: string;
  estimated_departure: string;
  estimated_arrival: string;
  status: string;
  cabin: string;
  fare_amount: number;
  currency: string;
  pnr: string;
  delay_minutes: number;
  is_replacement: boolean;
  replaces_flight_id: string | null;
}

export interface Hotel {
  id: string;
  provider_ref: string;
  hotel_name: string;
  city: string;
  check_in: string;
  check_out: string;
  expected_arrival: string;
  rate_amount: number;
  currency: string;
  status: string;
  last_note: string;
}

export interface Policy {
  max_price: number;
  currency: string;
  min_cabin: string;
  preferred_airlines: string[];
  blocked_airlines: string[];
  max_stops: number;
  max_arrival_delay_minutes: number;
  allow_airport_change: boolean;
  allow_overnight_layover: boolean;
  min_layover_minutes: number;
  minimum_connection_minutes: number;
  safety_buffer_minutes: number;
  auto_rebook_enabled: boolean;
  require_traveller_consent: boolean;
  auto_rebook_max_price: number;
  auto_hotel_update_enabled: boolean;
  weight_cost: number;
  weight_arrival: number;
  weight_stops: number;
  weight_airline: number;
  weight_risk: number;
}

export interface TravellerProfile {
  id: string;
  full_name: string;
  email: string;
  phone: string;
  loyalty_tier: string;
  trip_count: number;
}

export interface Connection {
  inbound: string;
  outbound: string;
  airport: string;
  scheduled_arrival: string;
  estimated_arrival: string;
  available_minutes: number;
  minimum_connection_minutes: number;
  terminal_transfer_minutes: number;
  safety_buffer_minutes: number;
  required_minutes: number;
  slack_minutes: number;
  feasible: boolean;
  risk: "SAFE" | "TIGHT" | "MISSED";
  airport_change: boolean;
}

export interface Disruption {
  id: string;
  trip_id: string;
  flight_id: string | null;
  event_key: string;
  type: "CANCELLATION" | "MAJOR_DELAY" | "MISSED_CONNECTION";
  severity: string;
  source: string;
  headline: string;
  detail: Record<string, any>;
  detected_at: string;
  acknowledged: boolean;
}

export interface Step {
  id: string;
  run_id: string;
  sequence: number;
  key: string;
  title: string;
  status: StepStatus;
  message: string;
  detail: Record<string, any>;
  started_at: string;
  ended_at: string | null;
}

export interface Segment {
  carrier: string;
  flight_number: string;
  origin: string;
  destination: string;
  departure: string;
  arrival: string;
  origin_terminal: string;
  destination_terminal: string;
}

export interface Offer {
  offer_id: string;
  provider: string;
  segments: Segment[];
  price: number;
  currency: string;
  cabin: string;
  seats_available: number;
  refundable: boolean;
  origin: string;
  destination: string;
  departure: string;
  arrival: string;
  stops: number;
  duration_minutes: number;
  carriers: string[];
  layovers: { airport: string; minutes: number; overnight: boolean; airport_change: boolean }[];
}

export interface OfferRecord {
  id: string;
  offer_id: string;
  rank: number;
  score: number;
  valid: boolean;
  rejections: { code: string; message: string }[];
  breakdown: Record<string, any>;
  outcome: string;
  offer: Offer;
}

export interface Booking {
  id: string;
  offer_id: string;
  status: string;
  provider_ref: string;
  price: number;
  currency: string;
  attempt: number;
  error: string;
  idempotency_key: string;
  created_at: string;
}

export interface NotificationMessage {
  id: string;
  channel: string;
  recipient: string;
  subject: string;
  body: string;
  status: string;
  generated_by: string;
  created_at: string;
}

export interface Run {
  id: string;
  trip_id: string;
  disruption_event_id: string;
  state: RunState;
  started_at: string;
  ended_at: string | null;
  selected_offer_id: string | null;
  offers_seen: number;
  offers_valid: number;
  attempts: number;
  hotel_updated: boolean;
  notified: boolean;
  failure_reason: string;
  manual_actions: { action: string; raised_at: string; resolved: boolean }[];
  explanation: string;
  correlation_id: string;
  steps?: Step[];
  offers?: OfferRecord[];
  bookings?: Booking[];
  notifications?: NotificationMessage[];
}

export interface Trip {
  id: string;
  code: string;
  origin: string;
  destination: string;
  purpose: string;
  status: string;
  record_locator: string;
  traveller: { id: string; full_name: string; email: string; phone: string; loyalty_tier: string };
  flights: Flight[];
  hotels: Hotel[];
  policy?: Policy;
  connections?: Connection[];
  disruptions?: Disruption[];
  runs?: Run[];
  latest_run?: Run | null;
  active_run?: Run | null;
  open_disruptions?: number;
}

export interface Metrics {
  providers: Record<string, string>;
  trips: { total: number; by_status: Record<string, number> };
  disruptions: { total: number; by_type: Record<string, number> };
  runs: {
    total: number;
    completed: number;
    partial_success: number;
    failed: number;
    in_flight: number;
    success_rate_pct: number;
    auto_rebooked: number;
    avg_duration_seconds: number;
    p95_duration_seconds: number;
    avg_detection_to_recovery_seconds: number;
  };
  offers: {
    evaluated: number;
    policy_valid: number;
    policy_rejected: number;
    rejection_reasons: Record<string, number>;
  };
  bookings: { confirmed: number; failed: number; retry_rate_pct: number };
  notifications: { sent: number; failed: number };
  audit_entries: number;
}

export interface AuditEntry {
  id: string;
  created_at: string;
  trip_id: string | null;
  run_id: string | null;
  correlation_id: string;
  actor: string;
  action: string;
  entity_type: string;
  entity_id: string;
  data: Record<string, any>;
}

export interface LiveEvent {
  type: string;
  trip_code: string;
  ts: string;
  payload: any;
  replayed?: boolean;
}

export interface DemoConfig {
  fail_revalidation_ranks: number[];
  fail_booking_ranks: number[];
  hotel_update_fails: boolean;
  notification_fails: boolean;
  force_no_alternatives: boolean;
  latency_multiplier: number;
}

export interface Scenario {
  key: string;
  title: string;
  description: string;
  overrides: Record<string, unknown>;
}

export interface ScenarioExecution {
  id: string;
  scenario_key: string;
  scenario_title: string;
  trip_code: string;
  run_id: string | null;
  disruption_event_id: string | null;
  triggered_by: string;
  duplicate_replayed: boolean;
  status: string;
  created_at: string;
}

export interface BusinessMetrics {
  generated_at: string;
  window_days: number;
  adoption: {
    travellers: number;
    trips: number;
    flights_monitored: number;
    trips_per_traveller: number;
  };
  automation: {
    runs_finished: number;
    hands_off: number;
    human_touched: number;
    automation_rate_pct: number;
    completed: number;
    partial: number;
    failed: number;
  };
  effort: {
    manual_baseline_minutes: number;
    agent_minutes_saved: number;
    agent_hours_saved: number;
    machine_minutes_spent: number;
    mean_recovery_seconds: number;
  };
  spend: {
    currency: string;
    rebooking_spend: number;
    bookings_confirmed: number;
    average_fare: number;
  };
  demand: {
    disruptions_total: number;
    disruptions_in_window: number;
    by_type: Record<string, number>;
    series: { date: string; disruptions: number; recovered: number }[];
  };
  strain: {
    rejection_reasons: Record<string, number>;
    offers_evaluated: number;
    notifications_sent: number;
  };
}

export interface ChatSource {
  type: string;
  id: string;
  label: string;
}

export interface ChatAction {
  action: string;
  label: string;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  provider: string;
  model: string;
  used_fallback: boolean;
  tool_name: string;
  tool_result: {
    booking?: ChatBooking;
    [key: string]: unknown;
  };
  sources: ChatSource[];
  suggested_actions: ChatAction[];
  latency_ms: number;
  created_at: string;
}

export interface ChatBookingOption {
  offer: Offer;
  rank: number;
  recommended: boolean;
  strengths: string[];
  policy_checks: { label: string; passed: boolean; detail: string }[];
  agent_advice?: {
    advantages?: string[];
    tradeoffs?: string[];
    policy_note?: string;
  };
}

export interface ChatBooking {
  state: string;
  requirements: Record<string, unknown>;
  options: ChatBookingOption[];
  selected_offer_id: string;
  result: {
    offer_id?: string;
    status?: string;
    provider_ref?: string;
    price?: number;
    currency?: string;
    offer?: Offer;
    booking_mode?: "demo" | "provider";
    trip_code?: string;
  };
  agent?: {
    provider: string;
    model: string;
    used_fallback: boolean;
    summary: string;
    inventory?: {
      source: string;
      live: boolean;
      used_inventory_fallback: boolean;
    };
  };
}

export interface ChatSession {
  id: string;
  trip_id: string;
  trip_code: string;
  created_at: string;
  updated_at: string;
  booking: ChatBooking;
  messages: ChatMessage[];
}
