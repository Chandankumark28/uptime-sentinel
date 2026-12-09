export type WebsiteStatus = "UP" | "DOWN" | "DEGRADED" | "PENDING" | "PAUSED" | "UNKNOWN";
export type Severity = "OK" | "INFO" | "WARNING" | "CRITICAL" | "UNKNOWN";
export type IncidentStatus = "open" | "investigating" | "resolved" | "closed";
export type IncidentSeverity = "critical" | "high" | "medium" | "low";

export interface Website {
  id: number;
  name: string;
  url: string;
  interval_seconds: number;
  timeout_seconds: number;
  expected_status: number | null;
  check_ssl: boolean;
  is_active: boolean;
  latency_warning_ms: number | null;
  latency_critical_ms: number | null;
  tags: string | null;
  status: WebsiteStatus;
  last_checked_at: string | null;
  last_success_at: string | null;
  last_status_code: number | null;
  last_latency_ms: number | null;
  last_error: string | null;
  consecutive_failures: number;
  next_check_at: string | null;
  created_at: string;
  updated_at: string;
  uptime_24h: number | null;
  uptime_7d: number | null;
  avg_latency_24h: number | null;
  ssl_days_remaining: number | null;
  ssl_status: Severity | null;
  active_incidents: number;
}

export interface WebsiteInput {
  name: string;
  url: string;
  interval_seconds?: number | null;
  timeout_seconds?: number | null;
  expected_status?: number | null;
  check_ssl: boolean;
  is_active: boolean;
  latency_warning_ms?: number | null;
  latency_critical_ms?: number | null;
  tags?: string | null;
}

export interface MonitoringResult {
  id: number;
  website_id: number;
  checked_at: string;
  is_up: boolean;
  status_code: number | null;
  latency_ms: number | null;
  error_type: string | null;
  error_message: string | null;
  severity: Severity;
  ssl_days_remaining: number | null;
  source: string;
}

export interface SSLCertificate {
  id: number;
  website_id: number;
  website_name: string | null;
  website_url: string | null;
  hostname: string;
  port: number;
  issuer: string | null;
  subject: string | null;
  serial_number: string | null;
  fingerprint_sha256: string | null;
  san: string[];
  not_before: string | null;
  not_after: string | null;
  days_remaining: number | null;
  is_trusted: boolean;
  is_expired: boolean;
  status: Severity;
  error: string | null;
  checked_at: string;
}

export interface SSLInspection extends Omit<SSLCertificate, "id" | "website_id" | "website_name" | "website_url" | "checked_at"> {}

export interface IncidentEvent {
  id: number;
  created_at: string;
  event_type: string;
  message: string;
  author: string;
}

export interface Alert {
  id: number;
  website_id: number | null;
  website_name: string | null;
  incident_id: number | null;
  category: string;
  severity: Severity;
  previous_severity: Severity | null;
  message: string;
  is_recovery: boolean;
  acknowledged: boolean;
  acknowledged_at: string | null;
  created_at: string;
}

export interface Incident {
  id: number;
  website_id: number | null;
  website_name: string | null;
  website_url: string | null;
  title: string;
  description: string | null;
  category: string;
  severity: IncidentSeverity;
  status: IncidentStatus;
  started_at: string;
  acknowledged_at: string | null;
  resolved_at: string | null;
  closed_at: string | null;
  duration_seconds: number;
  root_cause: string | null;
  corrective_actions: string | null;
  resolution_notes: string | null;
  auto_created: boolean;
  created_at: string;
  updated_at: string;
}

export interface IncidentDetail extends Incident {
  events: IncidentEvent[];
  alerts: Alert[];
}

export interface LogEntry {
  id: number;
  timestamp: string;
  level: string;
  event: string;
  message: string;
  website_id: number | null;
  website_url: string | null;
  http_status: number | null;
  latency_ms: number | null;
  ssl_status: string | null;
  severity: string | null;
  error: string | null;
  incident_id: number | null;
  extra: Record<string, unknown> | null;
}

export interface Page<T> {
  total: number;
  limit: number;
  offset: number;
  items: T[];
}

export interface Overview {
  total_websites: number;
  active_websites: number;
  paused_websites: number;
  websites_up: number;
  websites_degraded: number;
  websites_down: number;
  websites_pending: number;
  average_uptime_percent: number | null;
  overall_uptime_percent: number | null;
  average_latency_ms: number | null;
  active_incidents: number;
  ssl_expiring_soon: number;
  critical_alerts_24h: number;
  warning_alerts_24h: number;
  checks_24h: number;
  generated_at: string;
}

export interface TimePoint {
  timestamp: string;
  checks: number;
  failures: number;
  uptime_percent: number | null;
  avg_latency_ms: number | null;
  max_latency_ms: number | null;
}

export interface TimeSeries {
  hours: number;
  bucket_seconds: number;
  website_id: number | null;
  points: TimePoint[];
}

export interface LatencyByWebsite {
  bucket_seconds: number;
  websites: string[];
  points: Array<{ timestamp: string } & Record<string, number | string>>;
}

export interface IncidentStats {
  days: number;
  daily: Array<{ date: string; availability: number; ssl: number; latency: number; total: number; downtime_minutes: number }>;
  by_severity: Record<string, number>;
  by_status: Record<string, number>;
  mttr_seconds: number | null;
  total_downtime_minutes: number;
}

export interface ReportRow {
  website_id: number;
  name: string;
  url: string;
  status: WebsiteStatus;
  uptime_24h: number | null;
  uptime_7d: number | null;
  uptime_30d: number | null;
  checks: number;
  avg_latency_ms: number | null;
  max_latency_ms: number | null;
  incidents: number;
  downtime_minutes: number;
  ssl_days_remaining: number | null;
}

export interface MonitoringSettings {
  default_interval_seconds: number;
  default_timeout_seconds: number;
  latency_warning_ms: number;
  latency_critical_ms: number;
  ssl_info_days: number;
  ssl_warning_days: number;
  ssl_critical_days: number;
  failures_before_incident: number;
  incident_on_ssl_critical: boolean;
  incident_on_latency_critical: boolean;
  alert_on_recovery: boolean;
  scheduler_paused: boolean;
  log_level: "DEBUG" | "INFO" | "WARNING" | "ERROR";
  log_check_events: boolean;
  retention_days: number;
}

export interface IntegrationStatus {
  configured: boolean;
  detail: string;
  [key: string]: unknown;
}

export interface AlertCondition {
  severity: Severity;
  condition: string;
  opens_incident: boolean;
}

export interface AlertConditions {
  availability: AlertCondition[];
  latency: AlertCondition[];
  ssl: AlertCondition[];
  deduplication: string;
  recovery_notifications: boolean;
}

export interface HostMetric {
  id: number;
  hostname: string;
  source: string;
  platform: string | null;
  reported_at: string;
  cpu_percent: number | null;
  memory_percent: number | null;
  disk_percent: number | null;
  load_1m: number | null;
  uptime_seconds: number | null;
  nginx_status: string | null;
  nginx_active_connections: number | null;
  stale?: boolean;
  extra?: Record<string, unknown> | null;
}

export interface ProbeResult {
  id: number;
  probe_id: string;
  region: string;
  website_id: number | null;
  url: string;
  checked_at: string;
  is_up: boolean;
  status_code: number | null;
  latency_ms: number | null;
  error: string | null;
}

export interface LogArchive {
  id: number;
  created_at: string;
  target: string;
  location: string | null;
  record_count: number;
  size_bytes: number;
  status: string;
  error: string | null;
}

export interface Health {
  status: string;
  database: { ok: boolean; error: string | null; dialect: string };
  scheduler: { running: boolean; last_tick_at: string | null; checks_run: number; in_flight: number; tick_seconds: number };
  uptime_seconds: number;
  time: string;
}
