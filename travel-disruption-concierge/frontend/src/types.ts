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
  auto_rebook_max_price: number;
  auto_hotel_update_enabled: boolean;
  weight_cost: number;
  weight_arrival: number;
  weight_stops: number;
  weight_airline: number;
  weight_risk: number;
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
