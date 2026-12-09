import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, ExternalLink, Globe, Pencil, RefreshCw, ShieldCheck, Siren, Trash2 } from "lucide-react";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { fmtDate, fmtDateTime, fmtDuration, fmtMs, fmtPercent, timeAgo } from "../lib/format";
import { Heartbeat, LatencyChart, UptimeChart } from "../components/charts";
import { WebsiteForm } from "../components/WebsiteForm";
import {
  Button,
  Card,
  ConfirmDialog,
  EmptyState,
  ErrorBanner,
  IncidentSeverityBadge,
  IncidentStatusBadge,
  Pagination,
  Segmented,
  SeverityBadge,
  Spinner,
  StatusBadge,
  Table,
  cx,
  td,
  th,
} from "../components/ui";
import { useToast } from "../components/toast";

export default function WebsiteDetail() {
  const { id } = useParams();
  const wid = Number(id);
  const navigate = useNavigate();
  const toast = useToast();
  const [hours, setHours] = useState(24);
  const [offset, setOffset] = useState(0);
  const [failuresOnly, setFailuresOnly] = useState(false);
  const [editOpen, setEditOpen] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [checking, setChecking] = useState(false);

  const site = useApi(() => api.website(wid), [wid], 10000);
  const series = useApi(() => api.websiteTimeseries(wid, hours), [wid, hours], 30000);
  const results = useApi(() => api.websiteResults(wid, { limit: 25, offset, failures_only: failuresOnly }), [wid, offset, failuresOnly], 10000);
  const beats = useApi(() => api.websiteResults(wid, { limit: 60 }), [wid], 10000);
  const certs = useApi(() => api.certificates(), [wid], 30000);
  const incidents = useApi(() => api.incidents({ website_id: wid, limit: 10 }), [wid], 15000);

  const w = site.data;
  const cert = certs.data?.find((c) => c.website_id === wid);

  async function checkNow() {
    setChecking(true);
    try {
      const r = await api.checkWebsite(wid);
      toast(r.result.is_up ? "success" : "error", `${r.result.is_up ? "UP" : "DOWN"}${r.result.status_code ? ` · HTTP ${r.result.status_code}` : ""}${r.result.latency_ms != null ? ` · ${fmtMs(r.result.latency_ms)}` : ""}${r.result.error_message ? ` · ${r.result.error_message}` : ""}`);
      await Promise.all([site.reload(), results.reload(), beats.reload(), certs.reload(), incidents.reload(), series.reload()]);
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Check failed");
    } finally {
      setChecking(false);
    }
  }

  async function remove() {
    try {
      await api.deleteWebsite(wid);
      toast("success", "Website deleted");
      navigate("/websites");
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Delete failed");
    }
  }

  if (site.error) return <ErrorBanner message={site.error} onRetry={site.reload} />;
  if (!w) return <Spinner />;

  const stats = [
    { label: "Status", value: <StatusBadge status={w.status} /> },
    { label: "Response time", value: fmtMs(w.last_latency_ms) },
    { label: "Uptime 24h", value: fmtPercent(w.uptime_24h) },
    { label: "Uptime 7d", value: fmtPercent(w.uptime_7d) },
    { label: "Avg latency 24h", value: fmtMs(w.avg_latency_24h) },
    { label: "Last success", value: timeAgo(w.last_success_at) },
  ];

  return (
    <>
      <Link to="/websites" className="mb-4 inline-flex items-center gap-1.5 text-sm text-fg-muted hover:text-fg"><ArrowLeft size={15} /> Websites</Link>
      <div className="mb-6 flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="flex items-start gap-3">
          <div className="grid h-11 w-11 place-items-center rounded-xl border border-ink-600 bg-ink-800 text-brand-400"><Globe size={21} /></div>
          <div>
            <h1 className="text-xl font-semibold tracking-tight">{w.name}</h1>
            <a href={w.url} target="_blank" rel="noreferrer" className="mt-0.5 inline-flex items-center gap-1 font-mono text-sm text-fg-muted hover:text-brand-400">
              {w.url} <ExternalLink size={12} />
            </a>
            <div className="mt-1 text-xs text-fg-subtle">
              Every {w.interval_seconds}s · timeout {w.timeout_seconds}s · {w.expected_status ? `expects HTTP ${w.expected_status}` : "expects 2xx/3xx"}
              {w.tags && ` · ${w.tags}`} · last checked {timeAgo(w.last_checked_at)}
            </div>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" icon={RefreshCw} loading={checking} onClick={checkNow}>Check now</Button>
          <Button icon={Pencil} onClick={() => setEditOpen(true)}>Edit</Button>
          <Button variant="danger" icon={Trash2} onClick={() => setConfirmDelete(true)}>Delete</Button>
        </div>
      </div>

      {w.last_error && w.status !== "UP" && (
        <div className="mb-6"><ErrorBanner message={`Last error: ${w.last_error}`} /></div>
      )}

      <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6">
        {stats.map((s) => (
          <div key={s.label} className="card p-4">
            <div className="text-xs uppercase tracking-wider text-fg-subtle">{s.label}</div>
            <div className="mt-2 text-lg font-semibold tabular-nums">{s.value}</div>
          </div>
        ))}
      </div>

      <Card className="mt-6" title="Recent checks" subtitle="Last 60 checks, oldest left · hover a bar for details">
        {beats.data ? <Heartbeat results={beats.data.items} slots={60} /> : <Spinner />}
        <div className="mt-3 flex gap-4 text-xs text-fg-subtle">
          <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm bg-good" /> Up</span>
          <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm bg-warn" /> Degraded</span>
          <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm bg-crit" /> Down</span>
        </div>
      </Card>

      <div className="mt-6 flex justify-end">
        <Segmented value={hours} onChange={setHours} ariaLabel="Chart time range"
          options={[{ value: 1, label: "1h" }, { value: 6, label: "6h" }, { value: 24, label: "24h" }, { value: 168, label: "7d" }, { value: 720, label: "30d" }]} />
      </div>
      <div className="mt-3 grid gap-6 xl:grid-cols-2">
        <Card title="Uptime">{series.data ? <UptimeChart points={series.data.points} bucketSeconds={series.data.bucket_seconds} /> : <Spinner />}</Card>
        <Card title="Response time">
          {series.data ? <LatencyChart points={series.data.points} bucketSeconds={series.data.bucket_seconds} warnMs={w.latency_warning_ms ?? undefined} /> : <Spinner />}
        </Card>
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-3">
        <Card title={<span className="flex items-center gap-2"><ShieldCheck size={15} /> SSL certificate</span>}>
          {!w.url.startsWith("https") || !w.check_ssl ? (
            <p className="text-sm text-fg-subtle">SSL monitoring is not enabled for this website.</p>
          ) : !cert ? (
            <p className="text-sm text-fg-subtle">Certificate not inspected yet — run a check.</p>
          ) : (
            <dl className="space-y-2.5 text-sm">
              <div className="flex items-center justify-between"><dt className="text-fg-muted">Health</dt><dd><SeverityBadge severity={cert.status} /></dd></div>
              <div className="flex justify-between gap-4"><dt className="text-fg-muted">Issuer</dt><dd className="text-right">{cert.issuer ?? "—"}</dd></div>
              <div className="flex justify-between gap-4"><dt className="text-fg-muted">Subject</dt><dd className="text-right">{cert.subject ?? "—"}</dd></div>
              <div className="flex justify-between"><dt className="text-fg-muted">Expires</dt><dd>{fmtDate(cert.not_after)}</dd></div>
              <div className="flex justify-between"><dt className="text-fg-muted">Days remaining</dt>
                <dd className={cx("font-semibold tabular-nums", (cert.days_remaining ?? 0) <= 7 ? "text-[#f26b6c]" : (cert.days_remaining ?? 0) <= 30 ? "text-warn" : "text-fg")}>{cert.days_remaining ?? "—"}</dd></div>
              <div className="flex justify-between"><dt className="text-fg-muted">Trusted</dt><dd>{cert.is_trusted ? "Yes" : "No"}</dd></div>
              {cert.error && <p className="rounded-lg bg-crit/10 px-3 py-2 text-xs text-[#f7a1a1]">{cert.error}</p>}
              <Link to="/ssl" className="inline-block pt-1 text-xs text-brand-400 hover:underline">All certificates →</Link>
            </dl>
          )}
        </Card>

        <Card className="xl:col-span-2" title={<span className="flex items-center gap-2"><Siren size={15} /> Incidents</span>} bodyClassName="p-0">
          {!incidents.data?.items.length ? (
            <EmptyState icon={Siren} title="No incidents for this website" />
          ) : (
            <ul className="divide-y divide-ink-800">
              {incidents.data.items.map((i) => (
                <li key={i.id}>
                  <Link to={`/incidents/${i.id}`} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3 hover:bg-ink-850">
                    <span className="text-sm font-medium">#{i.id} {i.title}</span>
                    <span className="flex items-center gap-2 text-xs text-fg-subtle">
                      <IncidentSeverityBadge severity={i.severity} /> <IncidentStatusBadge status={i.status} /> {fmtDuration(i.duration_seconds)}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Card className="mt-6" title="Monitoring history" actions={
        <Segmented value={failuresOnly ? "f" : "a"} onChange={(v) => { setOffset(0); setFailuresOnly(v === "f"); }}
          options={[{ value: "a", label: "All" }, { value: "f", label: "Failures" }]} ariaLabel="History filter" />
      }>
        {!results.data ? <Spinner /> : !results.data.items.length ? (
          <EmptyState icon={Globe} title="Empty monitoring history" description="No checks recorded for this filter yet." />
        ) : (
          <>
            <Table>
              <thead><tr>
                <th className={th}>Time</th><th className={th}>Result</th><th className={th}>HTTP</th>
                <th className={cx(th, "text-right")}>Latency</th><th className={th}>Severity</th><th className={th}>Error</th><th className={th}>Source</th>
              </tr></thead>
              <tbody>
                {results.data.items.map((r) => (
                  <tr key={r.id} className="hover:bg-ink-850/60">
                    <td className={cx(td, "whitespace-nowrap text-xs text-fg-muted")}>{fmtDateTime(r.checked_at)}</td>
                    <td className={td}><span className={cx("font-medium", r.is_up ? "text-[#3fd45a]" : "text-[#f26b6c]")}>{r.is_up ? "UP" : "DOWN"}</span></td>
                    <td className={cx(td, "tabular-nums")}>{r.status_code ?? "—"}</td>
                    <td className={cx(td, "text-right tabular-nums")}>{fmtMs(r.latency_ms)}</td>
                    <td className={td}><SeverityBadge severity={r.severity} /></td>
                    <td className={cx(td, "max-w-[320px] truncate text-xs text-fg-muted")} title={r.error_message ?? ""}>{r.error_message ?? "—"}</td>
                    <td className={cx(td, "text-xs text-fg-subtle")}>{r.source}</td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pagination total={results.data.total} limit={25} offset={offset} onChange={setOffset} />
          </>
        )}
      </Card>

      <WebsiteForm open={editOpen} website={w} onClose={() => setEditOpen(false)} onSaved={() => site.reload()} />
      <ConfirmDialog open={confirmDelete} title="Delete website?" danger confirmLabel="Delete" onClose={() => setConfirmDelete(false)} onConfirm={remove}
        message={<>This permanently removes <b className="text-fg">{w.name}</b> and its entire monitoring history.</>} />
    </>
  );
}
