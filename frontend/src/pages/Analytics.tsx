import { useState } from "react";
import { Link } from "react-router-dom";
import { Activity, BarChart3, Clock, Download, Siren, Timer } from "lucide-react";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { fmtDuration, fmtMs, fmtPercent } from "../lib/format";
import { DowntimeBars, IncidentBars, LatencyChart, MultiLatencyChart, UptimeChart } from "../components/charts";
import { Button, Card, EmptyState, PageHeader, Segmented, Spinner, StatCard, StatusBadge, Table, cx, td, th } from "../components/ui";

const RANGES = [
  { value: 1, label: "24h" },
  { value: 7, label: "7d" },
  { value: 30, label: "30d" },
  { value: 90, label: "90d" },
];

function uptimeTone(v: number | null) {
  if (v === null) return "text-fg-subtle";
  if (v >= 99.9) return "text-[#3fd45a]";
  if (v >= 99) return "text-warn";
  return "text-[#f26b6c]";
}

export default function Analytics() {
  const [days, setDays] = useState(7);
  const hours = days * 24;
  const series = useApi(() => api.timeseries(hours), [hours], 60000);
  const perSite = useApi(() => api.latencyByWebsite(hours), [hours], 60000);
  const incidents = useApi(() => api.incidentStats(Math.max(days, 7)), [days], 60000);
  const report = useApi(() => api.report(days), [days], 60000);

  const points = series.data?.points ?? [];
  const totalChecks = points.reduce((a, p) => a + p.checks, 0);
  const totalFail = points.reduce((a, p) => a + p.failures, 0);
  const uptime = totalChecks ? ((totalChecks - totalFail) / totalChecks) * 100 : null;
  const lat = points.filter((p) => p.avg_latency_ms != null);
  const avgLat = lat.length ? lat.reduce((a, p) => a + (p.avg_latency_ms ?? 0) * p.checks, 0) / lat.reduce((a, p) => a + p.checks, 0) : null;

  return (
    <>
      <PageHeader title="Analytics" icon={BarChart3} subtitle="Uptime and downtime trends, response time analytics, incident frequency and historical reports"
        actions={<>
          <Segmented value={days} options={RANGES} onChange={setDays} ariaLabel="Report period" />
          <a href={api.reportCsvUrl(days)} download><Button icon={Download}>Export CSV</Button></a>
        </>} />

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <StatCard label="Uptime" icon={Activity} accent="good" value={fmtPercent(uptime, 3)} hint={`${totalChecks.toLocaleString()} checks · ${totalFail} failed`} />
        <StatCard label="Avg response" icon={Timer} accent="cyan" value={fmtMs(avgLat)} hint="weighted by checks" />
        <StatCard label="Downtime" icon={Clock} accent="crit" value={incidents.data ? `${incidents.data.total_downtime_minutes.toFixed(1)} min` : "—"} hint={`last ${Math.max(days, 7)} days`} />
        <StatCard label="MTTR" icon={Siren} accent="warn" value={fmtDuration(incidents.data?.mttr_seconds)} hint="mean time to recovery" />
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <Card title="Uptime trend" subtitle="Share of successful checks per interval, all websites">
          {series.data ? <UptimeChart points={points} bucketSeconds={series.data.bucket_seconds} /> : <Spinner />}
        </Card>
        <Card title="Downtime trend" subtitle="Minutes of availability incidents per day">
          {incidents.data ? <DowntimeBars data={incidents.data.daily} /> : <Spinner />}
        </Card>
        <Card title="Response time" subtitle="Average and peak latency, all websites">
          {series.data ? <LatencyChart points={points} bucketSeconds={series.data.bucket_seconds} /> : <Spinner />}
        </Card>
        <Card title="Incident frequency" subtitle="New incidents per day by category">
          {incidents.data ? <IncidentBars data={incidents.data.daily} /> : <Spinner />}
        </Card>
      </div>

      <Card className="mt-6" title="Response time by website" subtitle="Average latency of successful checks (up to 8 websites)">
        {perSite.data ? <MultiLatencyChart data={perSite.data} /> : <Spinner />}
      </Card>

      <Card className="mt-6" title="Historical availability report" subtitle={`Per-website SLA view · period: last ${days} day(s)`}>
        {!report.data ? <Spinner /> : !report.data.length ? <EmptyState icon={BarChart3} title="No websites to report on" /> : (
          <Table>
            <thead><tr>
              <th className={th}>Website</th><th className={th}>Status</th>
              <th className={cx(th, "text-right")}>24h</th><th className={cx(th, "text-right")}>7d</th><th className={cx(th, "text-right")}>30d</th>
              <th className={cx(th, "text-right")}>Checks</th><th className={cx(th, "text-right")}>Avg latency</th><th className={cx(th, "text-right")}>Peak</th>
              <th className={cx(th, "text-right")}>Incidents</th><th className={cx(th, "text-right")}>Downtime</th><th className={cx(th, "text-right")}>SSL days</th>
            </tr></thead>
            <tbody>
              {report.data.map((r) => (
                <tr key={r.website_id} className="hover:bg-ink-850/60">
                  <td className={td}><Link to={`/websites/${r.website_id}`} className="font-medium hover:text-brand-400">{r.name}</Link></td>
                  <td className={td}><StatusBadge status={r.status} /></td>
                  <td className={cx(td, "text-right tabular-nums", uptimeTone(r.uptime_24h))}>{fmtPercent(r.uptime_24h)}</td>
                  <td className={cx(td, "text-right tabular-nums", uptimeTone(r.uptime_7d))}>{fmtPercent(r.uptime_7d)}</td>
                  <td className={cx(td, "text-right tabular-nums", uptimeTone(r.uptime_30d))}>{fmtPercent(r.uptime_30d)}</td>
                  <td className={cx(td, "text-right tabular-nums text-fg-muted")}>{r.checks.toLocaleString()}</td>
                  <td className={cx(td, "text-right tabular-nums")}>{fmtMs(r.avg_latency_ms)}</td>
                  <td className={cx(td, "text-right tabular-nums text-fg-muted")}>{fmtMs(r.max_latency_ms)}</td>
                  <td className={cx(td, "text-right tabular-nums")}>{r.incidents}</td>
                  <td className={cx(td, "text-right tabular-nums")}>{r.downtime_minutes.toFixed(1)} min</td>
                  <td className={cx(td, "text-right tabular-nums")}>{r.ssl_days_remaining ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
    </>
  );
}
