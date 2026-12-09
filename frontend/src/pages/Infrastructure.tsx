import { useState } from "react";
import { Archive, Cloud, Cpu, Radar, Server } from "lucide-react";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { fmtBytes, fmtDuration, fmtMs, hostOf, timeAgo } from "../lib/format";
import { UsageBar } from "../components/charts";
import { Badge, Button, Card, EmptyState, PageHeader, Spinner, Table, cx, td, th } from "../components/ui";
import { useToast } from "../components/toast";

export default function Infrastructure() {
  const toast = useToast();
  const hosts = useApi(() => api.hosts(), [], 15000);
  const probes = useApi(() => api.probeSummary(), [], 15000);
  const archives = useApi(() => api.archives(), [], 30000);
  const integrations = useApi(() => api.integrations(), [], 30000);
  const [busy, setBusy] = useState<string | null>(null);

  async function runProbe() {
    setBusy("probe");
    try {
      const r = await api.runLocalProbe();
      toast("success", `Simulated probe ${r.probe_id} checked ${r.checked} websites (${r.down} down)`);
      await probes.reload();
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Probe failed");
    } finally {
      setBusy(null);
    }
  }
  async function runArchive() {
    setBusy("archive");
    try {
      const r = await api.runArchive(24);
      toast(r.status === "success" ? "success" : "error",
        r.status === "success" ? `Archived ${r.record_count} log records to ${r.target} (${fmtBytes(r.size_bytes)})` : `Archive failed: ${r.error}`);
      await Promise.all([archives.reload(), integrations.reload()]);
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Archive failed");
    } finally {
      setBusy(null);
    }
  }

  const azure = integrations.data?.azure_blob;
  const gcp = integrations.data?.gcp_probe;
  const regions = Array.from(new Set((probes.data ?? []).map((p) => p.region)));

  return (
    <>
      <PageHeader title="Infrastructure" icon={Server} subtitle="Host health (EC2 / Linux agents), external probes (GCP) and log archival (Azure Blob)" />

      <Card title={<span className="flex items-center gap-2"><Cpu size={15} /> Hosts</span>}
        subtitle="The backend host reports itself every minute; EC2 agents report via agent/host_agent.py">
        {!hosts.data ? <Spinner /> : !hosts.data.length ? (
          <EmptyState icon={Server} title="No host reports yet" description="The local sample appears within a minute of startup." />
        ) : (
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {hosts.data.map((h) => (
              <div key={`${h.hostname}-${h.source}`} className="rounded-xl border border-ink-700 bg-ink-850 p-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="truncate font-medium">{h.hostname}</div>
                    <div className="text-xs text-fg-subtle">{h.platform ?? "—"} · up {fmtDuration(h.uptime_seconds)}</div>
                  </div>
                  <div className="flex flex-col items-end gap-1">
                    <Badge tone={h.source === "agent" ? "brand" : "muted"}>{h.source === "agent" ? "EC2 agent" : "local"}</Badge>
                    {h.stale ? <Badge tone="warn">stale</Badge> : <Badge tone="good" pulse>live</Badge>}
                  </div>
                </div>
                <div className="mt-4 space-y-3">
                  <UsageBar label="CPU" value={h.cpu_percent} />
                  <UsageBar label="Memory" value={h.memory_percent} />
                  <UsageBar label="Disk" value={h.disk_percent} />
                </div>
                <div className="mt-3 flex justify-between text-xs text-fg-subtle">
                  <span>Load 1m: {h.load_1m?.toFixed(2) ?? "n/a"}</span>
                  <span>Nginx: <span className={cx(h.nginx_status === "up" ? "text-[#3fd45a]" : h.nginx_status === "down" ? "text-[#f26b6c]" : "")}>{h.nginx_status ?? "—"}</span>
                    {h.nginx_active_connections != null && ` (${h.nginx_active_connections} conns)`}</span>
                </div>
                <div className="mt-1 text-xs text-fg-subtle">Reported {timeAgo(h.reported_at)}</div>
              </div>
            ))}
          </div>
        )}
      </Card>

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <Card title={<span className="flex items-center gap-2"><Radar size={15} /> External probes</span>}
          subtitle={gcp?.detail}
          actions={<Button size="sm" icon={Radar} loading={busy === "probe"} onClick={runProbe}>Run simulated probe</Button>}
          bodyClassName="pt-3">
          <p className="mb-3 text-xs text-fg-subtle">
            Real probes run as a Google Cloud Function (<code className="font-mono">cloud/gcp_probe</code>) and post to <code className="font-mono">/api/probes/ingest</code>.
            Without GCP credentials, “Run simulated probe” executes the same check logic in-process, labelled <b>local-simulation</b>.
          </p>
          {!probes.data ? <Spinner /> : !probes.data.length ? (
            <EmptyState icon={Cloud} title="No probe results yet" description="Run a simulated probe or deploy the GCP function." />
          ) : (
            <>
              <div className="mb-2 flex flex-wrap gap-1.5">{regions.map((r) => <Badge key={r} tone={r.startsWith("local") ? "muted" : "brand"}>{r}</Badge>)}</div>
              <Table>
                <thead><tr><th className={th}>Region</th><th className={th}>Target</th><th className={th}>Result</th><th className={cx(th, "text-right")}>Latency</th><th className={th}>When</th></tr></thead>
                <tbody>
                  {probes.data.map((p) => (
                    <tr key={p.id}>
                      <td className={cx(td, "text-xs")}>{p.region}</td>
                      <td className={cx(td, "max-w-[200px] truncate")}>{hostOf(p.url)}</td>
                      <td className={td}><span className={p.is_up ? "text-[#3fd45a]" : "text-[#f26b6c]"}>{p.is_up ? "UP" : "DOWN"}</span>
                        {p.error && <div className="max-w-[200px] truncate text-xs text-fg-subtle" title={p.error}>{p.error}</div>}</td>
                      <td className={cx(td, "text-right tabular-nums")}>{fmtMs(p.latency_ms)}</td>
                      <td className={cx(td, "text-xs text-fg-subtle")}>{timeAgo(p.checked_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            </>
          )}
        </Card>

        <Card title={<span className="flex items-center gap-2"><Archive size={15} /> Log archival</span>}
          subtitle={azure?.detail}
          actions={<Button size="sm" icon={Archive} loading={busy === "archive"} onClick={runArchive}>Archive last 24h</Button>}
          bodyClassName="pt-3">
          <p className="mb-3 text-xs text-fg-subtle">
            Gzipped JSON-lines archives go to Azure Blob Storage when <code className="font-mono">AZURE_STORAGE_CONNECTION_STRING</code> is set,
            otherwise to the local <code className="font-mono">backend/archives/</code> folder. Runs automatically every 24h.
          </p>
          {!archives.data ? <Spinner /> : !archives.data.length ? (
            <EmptyState icon={Archive} title="No archives yet" />
          ) : (
            <ul className="divide-y divide-ink-800">
              {archives.data.map((a) => (
                <li key={a.id} className="py-2.5 text-sm">
                  <div className="flex items-center justify-between gap-2">
                    <span className="flex items-center gap-2">
                      <Badge tone={a.status === "success" ? "good" : "crit"}>{a.status}</Badge>
                      <Badge tone={a.target === "azure" ? "brand" : "muted"}>{a.target}</Badge>
                      {a.record_count} records · {fmtBytes(a.size_bytes)}
                    </span>
                    <span className="text-xs text-fg-subtle">{timeAgo(a.created_at)}</span>
                  </div>
                  <div className="mt-1 truncate font-mono text-xs text-fg-subtle" title={a.location ?? a.error ?? ""}>{a.error ?? a.location}</div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}
