import type {
  Alert,
  AlertConditions,
  Health,
  HostMetric,
  Incident,
  IncidentDetail,
  IncidentStats,
  IntegrationStatus,
  LatencyByWebsite,
  LogArchive,
  LogEntry,
  MonitoringResult,
  MonitoringSettings,
  Overview,
  Page,
  ProbeResult,
  ReportRow,
  SSLCertificate,
  SSLInspection,
  TimeSeries,
  Website,
  WebsiteInput,
} from "./types";

export const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? "";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function formatDetail(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d) => {
        const item = d as { loc?: unknown[]; msg?: string };
        const field = item.loc?.filter((x) => x !== "body").join(".");
        return field ? `${field}: ${item.msg}` : item.msg;
      })
      .join("; ");
  }
  return JSON.stringify(detail);
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init.headers ?? {}) },
    });
  } catch {
    throw new ApiError(0, "Cannot reach the UptimeSentinel API. Is the backend running?");
  }
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body?.detail) message = formatDetail(body.detail);
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, message);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export function qs(params: Record<string, string | number | boolean | null | undefined>): string {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") search.set(k, String(v));
  });
  const s = search.toString();
  return s ? `?${s}` : "";
}

const post = <T>(path: string, body?: unknown) =>
  request<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
const patch = <T>(path: string, body: unknown) => request<T>(path, { method: "PATCH", body: JSON.stringify(body) });
const put = <T>(path: string, body: unknown) => request<T>(path, { method: "PUT", body: JSON.stringify(body) });
const del = (path: string) => request<void>(path, { method: "DELETE" });

export const api = {
  // websites
  websites: (params: { q?: string; status?: string } = {}) => request<Website[]>(`/api/websites${qs(params)}`),
  website: (id: number) => request<Website>(`/api/websites/${id}`),
  createWebsite: (data: WebsiteInput) => post<Website>("/api/websites", data),
  updateWebsite: (id: number, data: Partial<WebsiteInput>) => patch<Website>(`/api/websites/${id}`, data),
  deleteWebsite: (id: number) => del(`/api/websites/${id}`),
  checkWebsite: (id: number) =>
    post<{ website: Website; result: MonitoringResult; ssl: SSLCertificate | null }>(`/api/websites/${id}/check`),
  websiteResults: (id: number, params: { limit?: number; offset?: number; failures_only?: boolean } = {}) =>
    request<Page<MonitoringResult>>(`/api/websites/${id}/results${qs(params)}`),
  websiteTimeseries: (id: number, hours: number) => request<TimeSeries>(`/api/websites/${id}/timeseries${qs({ hours })}`),

  // ssl
  certificates: () => request<SSLCertificate[]>("/api/ssl/certificates"),
  inspectSSL: (hostname: string, port = 443) => post<SSLInspection>("/api/ssl/inspect", { hostname, port }),
  refreshCertificate: (websiteId: number) => post<SSLCertificate>(`/api/ssl/certificates/${websiteId}/refresh`),

  // incidents
  incidents: (params: Record<string, string | number | undefined> = {}) =>
    request<Page<Incident>>(`/api/incidents${qs(params)}`),
  incident: (id: number) => request<IncidentDetail>(`/api/incidents/${id}`),
  createIncident: (data: { title: string; description?: string; website_id?: number | null; severity: string; category: string }) =>
    post<IncidentDetail>("/api/incidents", data),
  updateIncident: (id: number, data: Record<string, unknown>) => patch<IncidentDetail>(`/api/incidents/${id}`, data),
  addIncidentNote: (id: number, message: string, author: string) =>
    post<IncidentDetail>(`/api/incidents/${id}/notes`, { message, author }),
  deleteIncident: (id: number) => del(`/api/incidents/${id}`),

  // alerts
  alerts: (params: Record<string, string | number | boolean | undefined> = {}) =>
    request<Page<Alert>>(`/api/alerts${qs(params)}`),
  alertSummary: () => request<{ unacknowledged: Record<string, number>; total_unacknowledged: number }>("/api/alerts/summary"),
  alertConditions: () => request<AlertConditions>("/api/alerts/conditions"),
  acknowledgeAlert: (id: number) => post<Alert>(`/api/alerts/${id}/acknowledge`),
  acknowledgeAll: () => post<{ acknowledged: number }>("/api/alerts/acknowledge-all"),

  // logs
  logs: (params: Record<string, string | number | undefined> = {}) => request<Page<LogEntry>>(`/api/logs${qs(params)}`),
  logEvents: () => request<string[]>("/api/logs/events"),
  logExportUrl: (params: Record<string, string | number | undefined>) => `${API_BASE}/api/logs/export${qs(params)}`,

  // analytics
  overview: () => request<Overview>("/api/analytics/overview"),
  timeseries: (hours: number, websiteId?: number) =>
    request<TimeSeries>(`/api/analytics/timeseries${qs({ hours, website_id: websiteId })}`),
  latencyByWebsite: (hours: number) => request<LatencyByWebsite>(`/api/analytics/latency-by-website${qs({ hours })}`),
  incidentStats: (days: number) => request<IncidentStats>(`/api/analytics/incidents${qs({ days })}`),
  report: (days: number) => request<ReportRow[]>(`/api/analytics/report${qs({ days })}`),
  reportCsvUrl: (days: number) => `${API_BASE}/api/analytics/report.csv${qs({ days })}`,

  // system
  health: () => request<Health>("/api/health"),
  settings: () => request<MonitoringSettings>("/api/settings"),
  updateSettings: (data: Partial<MonitoringSettings>) => put<MonitoringSettings>("/api/settings", data),
  integrations: () => request<Record<string, IntegrationStatus>>("/api/integrations"),
  runSchedulerTick: () => post<Health["scheduler"]>("/api/system/scheduler/run"),

  // cloud & infra
  hosts: () => request<HostMetric[]>("/api/infrastructure/hosts"),
  hostHistory: (hostname: string, hours = 6) =>
    request<HostMetric[]>(`/api/infrastructure/hosts/${encodeURIComponent(hostname)}/history${qs({ hours })}`),
  probeSummary: () => request<ProbeResult[]>("/api/probes/summary"),
  runLocalProbe: () => post<{ probe_id: string; region: string; checked: number; down: number }>("/api/probes/run-local"),
  archives: () => request<LogArchive[]>("/api/integrations/archives"),
  runArchive: (hours: number) => post<LogArchive>("/api/integrations/archive", { hours }),

  // demo
  demoMode: () => request<{ mode: string; changed_at: string }>("/api/demo/target/mode"),
  setDemoMode: (mode: string) => post<{ mode: string; changed_at: string }>("/api/demo/target/mode", { mode }),
};
