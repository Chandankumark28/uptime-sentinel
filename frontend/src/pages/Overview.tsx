import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Activity,
  ArrowUpRight,
  CheckCircle2,
  Gauge,
  Globe,
  LayoutDashboard,
  RefreshCw,
  ShieldAlert,
  Siren,
  Timer,
  XCircle,
} from "lucide-react";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { fmtDuration, fmtMs, fmtPercent, hostOf, timeAgo } from "../lib/format";
import { LatencyChart, UptimeChart } from "../components/charts";
import {
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  IncidentSeverityBadge,
  IncidentStatusBadge,
  PageHeader,
  Segmented,
  SeverityBadge,
  Spinner,
  StatCard,
  StatusBadge,
  cx,
} from "../components/ui";
import { useToast } from "../components/toast";

const RANGES = [
  { value: 1, label: "1h" },
  { value: 6, label: "6h" },
  { value: 24, label: "24h" },
  { value: 168, label: "7d" },
];

export default function Overview() {
  const navigate = useNavigate();
  const toast = useToast();
  const [hours, setHours] = useState(24);
  const [refreshing, setRefreshing] = useState(false);
  const overview = useApi(() => api.overview(), [], 10000);
  const series = useApi(() => api.timeseries(hours), [hours], 30000);
  const websites = useApi(() => api.websites(), [], 10000);
  const incidents = useApi(() => api.incidents({ limit: 6 }), [], 15000);
  const activity = useApi(() => api.logs({ event: "check.", limit: 10 }), [], 10000);
  const settings = useApi(() => api.settings(), []);

  const o = overview.data;

  async function refreshAll() {
    setRefreshing(true);
    try {
      const s = await api.runSchedulerTick();
      await Promise.all([overview.reload(), series.reload(), websites.reload(), incidents.reload(), activity.reload()]);
      toast("success", `Scheduler tick complete — ${s.checks_run} checks run since start`);
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Refresh failed");
    } finally {
      setRefreshing(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Overview"
        subtitle="Real-time availability, latency, certificates and incidents across all monitored websites"
        icon={LayoutDashboard}
        actions={
          <>
            <Segmented value={hours} options={RANGES} onChange={setHours} ariaLabel="Chart time range" />
            <Button icon={RefreshCw} loading={refreshing} onClick={refreshAll}>Run due checks</Button>
          </>
        }
      />

      {overview.error && <div className="mb-4"><ErrorBanner message={overview.error} onRetry={overview.reload} /></div>}

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4 xl:grid-cols-7">
        <StatCard label="Websites" icon={Globe} value={o?.total_websites ?? "—"}
          hint={o ? `${o.active_websites} active · ${o.paused_websites} paused` : undefined} onClick={() => navigate("/websites")} />
        <StatCard label="Online" icon={CheckCircle2} accent="good" value={o ? o.websites_up + o.websites_degraded : "—"}
          hint={o ? `${o.websites_degraded} degraded` : undefined} onClick={() => navigate("/websites?status=UP")} />
        <StatCard label="Down" icon={XCircle} accent="crit" value={o?.websites_down ?? "—"}
          hint={o ? `${o.websites_pending} pending first check` : undefined} onClick={() => navigate("/websites?status=DOWN")} />
        <StatCard label="Avg uptime 24h" icon={Activity} accent="info" value={fmtPercent(o?.average_uptime_percent)}
          hint={o ? `${o.checks_24h.toLocaleString()} checks` : undefined} onClick={() => navigate("/analytics")} />
        <StatCard label="Avg latency" icon={Timer} accent="cyan" value={fmtMs(o?.average_latency_ms)} hint="successful checks, 24h"
          onClick={() => navigate("/analytics")} />
        <StatCard label="Active incidents" icon={Siren} accent={o && o.active_incidents > 0 ? "crit" : "good"} value={o?.active_incidents ?? "—"}
          hint={o ? `${o.critical_alerts_24h} critical alerts 24h` : undefined} onClick={() => navigate("/incidents?status=open,investigating")} />
        <StatCard label="SSL attention" icon={ShieldAlert} accent={o && o.ssl_expiring_soon > 0 ? "warn" : "good"} value={o?.ssl_expiring_soon ?? "—"}
          hint={settings.data ? `expiring ≤ ${settings.data.ssl_info_days}d or invalid` : undefined} onClick={() => navigate("/ssl")} />
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <Card title="Uptime history" subtitle={`All websites · ${hours >= 24 ? `${hours / 24}d` : `${hours}h`} · % of successful checks per interval`}>
          {series.loading && !series.data ? <Spinner /> : series.data && <UptimeChart points={series.data.points} bucketSeconds={series.data.bucket_seconds} />}
        </Card>
        <Card title="Response time" subtitle="Average and peak latency of successful checks">
          {series.loading && !series.data ? <Spinner /> : series.data && (
            <LatencyChart points={series.data.points} bucketSeconds={series.data.bucket_seconds} warnMs={settings.data?.latency_warning_ms} />
          )}
        </Card>
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-3">
        <Card
          className="xl:col-span-2"
          title="Website status"
          subtitle="Live state of every monitored endpoint"
          actions={<Link to="/websites" className="inline-flex items-center gap-1 text-xs text-brand-400 hover:underline">Manage <ArrowUpRight size={12} /></Link>}
          bodyClassName="p-0"
        >
          {websites.loading && !websites.data ? <Spinner /> : !websites.data?.length ? (
            <EmptyState icon={Globe} title="No websites yet" description="Add a website to start monitoring."
              action={<Button variant="primary" onClick={() => navigate("/websites?new=1")}>Add website</Button>} />
          ) : (
            <ul className="divide-y divide-ink-800">
              {websites.data.map((w) => (
                <li key={w.id}>
                  <Link to={`/websites/${w.id}`} className="grid grid-cols-[1fr_auto] items-center gap-3 px-5 py-3 transition hover:bg-ink-850 sm:grid-cols-[minmax(0,1.6fr)_110px_90px_90px_90px]">
                    <div className="min-w-0">
                      <div className="truncate text-sm font-medium">{w.name}</div>
                      <div className="truncate text-xs text-fg-subtle">{hostOf(w.url)}</div>
                    </div>
                    <div><StatusBadge status={w.status} /></div>
                    <div className="hidden text-right text-sm tabular-nums sm:block">{fmtPercent(w.uptime_24h, 1)}</div>
                    <div className="hidden text-right text-sm tabular-nums text-fg-muted sm:block">{fmtMs(w.last_latency_ms)}</div>
                    <div className="hidden text-right text-xs text-fg-subtle sm:block">{timeAgo(w.last_checked_at)}</div>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="Recent incidents" actions={<Link to="/incidents" className="inline-flex items-center gap-1 text-xs text-brand-400 hover:underline">All <ArrowUpRight size={12} /></Link>} bodyClassName="p-0">
          {incidents.loading && !incidents.data ? <Spinner /> : !incidents.data?.items.length ? (
            <EmptyState icon={CheckCircle2} title="No incidents" description="Incidents are opened automatically when checks fail." />
          ) : (
            <ul className="divide-y divide-ink-800">
              {incidents.data.items.map((i) => (
                <li key={i.id}>
                  <Link to={`/incidents/${i.id}`} className="block px-5 py-3 transition hover:bg-ink-850">
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-sm font-medium">#{i.id} {i.title}</span>
                      <IncidentStatusBadge status={i.status} />
                    </div>
                    <div className="mt-1.5 flex items-center gap-2 text-xs text-fg-subtle">
                      <IncidentSeverityBadge severity={i.severity} />
                      <span>{timeAgo(i.started_at)}</span>
                      <span>·</span>
                      <span>{fmtDuration(i.duration_seconds)}</span>
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Card className="mt-6" title="Recent monitoring activity" subtitle="Latest structured check events"
        actions={<Link to="/logs" className="inline-flex items-center gap-1 text-xs text-brand-400 hover:underline">Logs <ArrowUpRight size={12} /></Link>}
        bodyClassName="p-0">
        {activity.loading && !activity.data ? <Spinner /> : !activity.data?.items.length ? (
          <EmptyState icon={Gauge} title="No checks yet" description="The scheduler will record results within a few seconds." />
        ) : (
          <ul className="divide-y divide-ink-800 font-mono text-xs">
            {activity.data.items.map((l) => (
              <li key={l.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-2.5">
                <span className="w-20 shrink-0 text-fg-subtle">{new Date(l.timestamp).toLocaleTimeString()}</span>
                <SeverityBadge severity={l.severity} />
                <span className={cx("min-w-0 flex-1 truncate font-sans text-sm", l.event === "check.failed" ? "text-[#f7a1a1]" : "text-fg")}>{l.message}</span>
                {l.http_status && <span className="text-fg-subtle">HTTP {l.http_status}</span>}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}
