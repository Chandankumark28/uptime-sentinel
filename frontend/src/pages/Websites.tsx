import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { FlaskConical, Globe, Pause, Pencil, Play, Plus, RefreshCw, Search, Trash2 } from "lucide-react";
import { api } from "../lib/api";
import { useApi, useDebounced } from "../lib/hooks";
import { fmtMs, fmtPercent, timeAgo } from "../lib/format";
import type { Website } from "../lib/types";
import { WebsiteForm } from "../components/WebsiteForm";
import {
  Badge,
  Button,
  Card,
  ConfirmDialog,
  EmptyState,
  ErrorBanner,
  PageHeader,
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

const STATUS_OPTIONS = [
  { value: "", label: "All" },
  { value: "UP", label: "Up" },
  { value: "DEGRADED", label: "Degraded" },
  { value: "DOWN", label: "Down" },
  { value: "PAUSED", label: "Paused" },
];

function DemoSimulator({ onChanged }: { onChanged: () => void }) {
  const toast = useToast();
  const mode = useApi(() => api.demoMode(), [], 10000);
  const [busy, setBusy] = useState<string | null>(null);
  if (mode.error) return null; // demo mode disabled on the backend
  async function set(m: string) {
    setBusy(m);
    try {
      await api.setDemoMode(m);
      await mode.reload();
      toast("info", `Demo target switched to "${m}". The next check of "Demo Target (simulated)" will reflect it — or press Check now.`);
      onChanged();
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Failed");
    } finally {
      setBusy(null);
    }
  }
  const options: Array<[string, string]> = [["up", "Healthy"], ["slow", "Slow (1.6 s)"], ["error", "HTTP 500"], ["down", "Outage (503)"]];
  return (
    <Card className="mb-6" title={<span className="flex items-center gap-2"><FlaskConical size={15} className="text-accent-400" /> Outage simulator</span>}
      subtitle="Controls the built-in /api/demo/target endpoint so you can demonstrate alerting, incident creation and recovery end to end.">
      <div className="flex flex-wrap items-center gap-2">
        <span className="mr-2 text-sm text-fg-muted">Current mode: <span className="font-semibold text-fg">{mode.data?.mode ?? "…"}</span></span>
        {options.map(([m, label]) => (
          <Button key={m} size="sm" variant={mode.data?.mode === m ? "primary" : "secondary"} loading={busy === m} onClick={() => set(m)}>
            {label}
          </Button>
        ))}
      </div>
    </Card>
  );
}

export default function Websites() {
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState("");
  const status = params.get("status") ?? "";
  const debounced = useDebounced(q);
  const list = useApi(() => api.websites({ q: debounced, status }), [debounced, status], 10000);
  const [editing, setEditing] = useState<Website | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [deleting, setDeleting] = useState<Website | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [checking, setChecking] = useState<Set<number>>(new Set());

  useEffect(() => {
    if (params.get("new") === "1") {
      setEditing(null);
      setFormOpen(true);
      params.delete("new");
      setParams(params, { replace: true });
    }
  }, [params, setParams]);

  async function checkNow(w: Website) {
    setChecking((s) => new Set(s).add(w.id));
    try {
      const r = await api.checkWebsite(w.id);
      toast(r.result.is_up ? "success" : "error",
        `${w.name}: ${r.result.is_up ? "UP" : "DOWN"}${r.result.status_code ? ` · HTTP ${r.result.status_code}` : ""}${r.result.latency_ms != null ? ` · ${fmtMs(r.result.latency_ms)}` : ""}${r.result.error_message ? ` · ${r.result.error_message}` : ""}`);
      await list.reload();
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Check failed");
    } finally {
      setChecking((s) => {
        const n = new Set(s);
        n.delete(w.id);
        return n;
      });
    }
  }

  async function togglePause(w: Website) {
    try {
      await api.updateWebsite(w.id, { is_active: !w.is_active });
      toast("success", w.is_active ? `Paused ${w.name}` : `Resumed ${w.name}`);
      await list.reload();
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Update failed");
    }
  }

  async function confirmDelete() {
    if (!deleting) return;
    setDeleteBusy(true);
    try {
      await api.deleteWebsite(deleting.id);
      toast("success", `Deleted ${deleting.name}`);
      setDeleting(null);
      await list.reload();
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Delete failed");
    } finally {
      setDeleteBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Website Monitoring"
        subtitle="Register endpoints, tune intervals and thresholds, and run checks on demand"
        icon={Globe}
        actions={<Button variant="primary" icon={Plus} onClick={() => { setEditing(null); setFormOpen(true); }}>Add website</Button>}
      />

      <DemoSimulator onChanged={list.reload} />

      <Card bodyClassName="pt-4">
        <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="relative w-full sm:max-w-xs">
            <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-fg-subtle" />
            <input className="input pl-9" placeholder="Search name or URL…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search websites" />
          </div>
          <Segmented value={status} options={STATUS_OPTIONS} ariaLabel="Filter by status"
            onChange={(v) => { if (v) params.set("status", v); else params.delete("status"); setParams(params, { replace: true }); }} />
        </div>

        {list.error && <ErrorBanner message={list.error} onRetry={list.reload} />}
        {list.loading && !list.data ? <Spinner /> : !list.data?.length ? (
          <EmptyState icon={Globe} title={q || status ? "No websites match" : "No websites yet"}
            description={q || status ? "Try a different search or filter." : "Add your first website to start monitoring uptime, latency and SSL."}
            action={!q && !status ? <Button variant="primary" icon={Plus} onClick={() => setFormOpen(true)}>Add website</Button> : undefined} />
        ) : (
          <Table>
            <thead>
              <tr>
                <th className={th}>Website</th>
                <th className={th}>Status</th>
                <th className={cx(th, "text-right")}>Response</th>
                <th className={cx(th, "text-right")}>Uptime 24h</th>
                <th className={cx(th, "hidden text-right 2xl:table-cell")}>Uptime 7d</th>
                <th className={th}>SSL</th>
                <th className={th}>Last checked</th>
                <th className={cx(th, "text-right")}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {list.data.map((w) => (
                <tr key={w.id} className="transition hover:bg-ink-850/70">
                  <td className={td}>
                    <Link to={`/websites/${w.id}`} className="group block min-w-0">
                      <div className="flex items-center gap-2 font-medium group-hover:text-brand-400">
                        {w.name}
                        {w.active_incidents > 0 && <Badge tone="crit">{w.active_incidents} incident{w.active_incidents > 1 ? "s" : ""}</Badge>}
                      </div>
                      <div className="max-w-[320px] truncate text-xs text-fg-subtle">{w.url}</div>
                    </Link>
                  </td>
                  <td className={td}>
                    <StatusBadge status={w.status} />
                    {w.last_error && w.status !== "UP" && <div className="mt-1 max-w-[220px] truncate text-xs text-fg-subtle" title={w.last_error}>{w.last_error}</div>}
                  </td>
                  <td className={cx(td, "text-right tabular-nums")}>
                    {fmtMs(w.last_latency_ms)}
                    {w.last_status_code && <div className="text-xs text-fg-subtle">HTTP {w.last_status_code}</div>}
                  </td>
                  <td className={cx(td, "text-right tabular-nums")}>{fmtPercent(w.uptime_24h)}</td>
                  <td className={cx(td, "hidden text-right tabular-nums text-fg-muted 2xl:table-cell")}>{fmtPercent(w.uptime_7d)}</td>
                  <td className={td}>
                    {!w.url.startsWith("https") || !w.check_ssl ? <span className="text-xs text-fg-subtle">n/a</span> : w.ssl_status ? (
                      <div className="flex flex-col items-start gap-1">
                        <SeverityBadge severity={w.ssl_status} />
                        {w.ssl_days_remaining != null && <span className="text-xs text-fg-subtle">{w.ssl_days_remaining < 0 ? `expired ${-w.ssl_days_remaining}d ago` : `${w.ssl_days_remaining}d left`}</span>}
                      </div>
                    ) : <span className="text-xs text-fg-subtle">pending</span>}
                  </td>
                  <td className={cx(td, "whitespace-nowrap text-xs text-fg-muted")}>
                    {timeAgo(w.last_checked_at)}
                    <div className="text-fg-subtle">every {w.interval_seconds}s</div>
                  </td>
                  <td className={cx(td, "text-right")}>
                    <div className="flex justify-end gap-1">
                      <Button size="sm" variant="ghost" icon={RefreshCw} loading={checking.has(w.id)} onClick={() => checkNow(w)} title="Check now" aria-label={`Check ${w.name} now`}><span className="hidden 2xl:inline">Check</span></Button>
                      <Button size="sm" variant="ghost" icon={w.is_active ? Pause : Play} onClick={() => togglePause(w)} title={w.is_active ? "Pause" : "Resume"} aria-label={`${w.is_active ? "Pause" : "Resume"} ${w.name}`} />
                      <Button size="sm" variant="ghost" icon={Pencil} onClick={() => { setEditing(w); setFormOpen(true); }} title="Edit" aria-label={`Edit ${w.name}`} />
                      <Button size="sm" variant="ghost" icon={Trash2} onClick={() => setDeleting(w)} title="Delete" aria-label={`Delete ${w.name}`} className="hover:text-crit" />
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>

      <WebsiteForm open={formOpen} website={editing} onClose={() => setFormOpen(false)} onSaved={() => list.reload()} />
      <ConfirmDialog
        open={!!deleting}
        title="Delete website?"
        danger
        loading={deleteBusy}
        confirmLabel="Delete website"
        onClose={() => setDeleting(null)}
        onConfirm={confirmDelete}
        message={<>This permanently removes <b className="text-fg">{deleting?.name}</b> and all of its monitoring history, certificate data, alerts and incidents.</>}
      />
    </>
  );
}
