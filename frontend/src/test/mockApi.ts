import { vi } from "vitest";

/** Minimal fixture backend for component tests: routes fetch() calls by path. */
export const website = {
  id: 1, name: "Example", url: "https://example.test", interval_seconds: 60, timeout_seconds: 10, expected_status: null,
  check_ssl: true, is_active: true, latency_warning_ms: null, latency_critical_ms: null, tags: null, status: "UP",
  last_checked_at: new Date().toISOString(), last_success_at: new Date().toISOString(), last_status_code: 200,
  last_latency_ms: 123, last_error: null, consecutive_failures: 0, next_check_at: null,
  created_at: new Date().toISOString(), updated_at: new Date().toISOString(), uptime_24h: 99.5, uptime_7d: 99.9,
  avg_latency_24h: 140, ssl_days_remaining: 80, ssl_status: "OK", active_incidents: 0,
};

const overview = {
  total_websites: 3, active_websites: 3, paused_websites: 0, websites_up: 2, websites_degraded: 0, websites_down: 1,
  websites_pending: 0, average_uptime_percent: 97.25, overall_uptime_percent: 97, average_latency_ms: 210,
  active_incidents: 1, ssl_expiring_soon: 1, critical_alerts_24h: 2, warning_alerts_24h: 0, checks_24h: 420,
  generated_at: new Date().toISOString(),
};

const settings = {
  default_interval_seconds: 60, default_timeout_seconds: 10, latency_warning_ms: 1000, latency_critical_ms: 3000,
  ssl_info_days: 30, ssl_warning_days: 15, ssl_critical_days: 7, failures_before_incident: 1,
  incident_on_ssl_critical: true, incident_on_latency_critical: false, alert_on_recovery: true, scheduler_paused: false,
  log_level: "INFO", log_check_events: true, retention_days: 30,
};

const page = (items: unknown[]) => ({ total: items.length, limit: 50, offset: 0, items });

export interface Call { method: string; path: string; body: unknown }

export function installMockApi(overrides: Record<string, unknown> = {}) {
  const calls: Call[] = [];
  const routes: Record<string, unknown> = {
    "GET /api/analytics/overview": overview,
    "GET /api/analytics/timeseries": { hours: 24, bucket_seconds: 900, website_id: null, points: [] },
    "GET /api/websites": [website],
    "GET /api/incidents": page([]),
    "GET /api/logs": page([]),
    "GET /api/settings": settings,
    "GET /api/alerts/summary": { unacknowledged: { CRITICAL: 2 }, total_unacknowledged: 2 },
    "GET /api/health": { status: "ok", database: { ok: true, error: null, dialect: "sqlite" },
      scheduler: { running: true, last_tick_at: new Date().toISOString(), checks_run: 5, in_flight: 0, tick_seconds: 5 },
      uptime_seconds: 10, time: new Date().toISOString() },
    "GET /api/demo/target/mode": { mode: "up", changed_at: new Date().toISOString() },
    "POST /api/websites": { ...website, id: 2, name: "New site", url: "https://new.test" },
    ...overrides,
  };
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    const method = (init?.method ?? "GET").toUpperCase();
    const key = `${method} ${url.pathname}`;
    calls.push({ method, path: url.pathname + url.search, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    if (!(key in routes)) return new Response(JSON.stringify({ detail: `no mock for ${key}` }), { status: 404 });
    const value = routes[key];
    if (value instanceof Response) return value;
    return new Response(JSON.stringify(value), { status: method === "POST" ? 201 : 200, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fetchMock);
  return { calls, fetchMock };
}
