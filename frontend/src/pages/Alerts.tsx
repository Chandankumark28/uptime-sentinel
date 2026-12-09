import { useState } from "react";
import { Link } from "react-router-dom";
import { BellRing, Check, CheckCheck, CheckCircle2, Settings2 } from "lucide-react";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { fmtDateTime, timeAgo } from "../lib/format";
import { Badge, Button, Card, EmptyState, ErrorBanner, PageHeader, Pagination, Segmented, SeverityBadge, Spinner, StatCard, Table, cx, td, th } from "../components/ui";
import { useToast } from "../components/toast";

const LIMIT = 25;

export default function Alerts() {
  const toast = useToast();
  const [severity, setSeverity] = useState("");
  const [category, setCategory] = useState("");
  const [kind, setKind] = useState<"all" | "problems" | "recovery" | "unack">("all");
  const [offset, setOffset] = useState(0);
  const params = {
    severity,
    category,
    limit: LIMIT,
    offset,
    recovery: kind === "recovery" ? true : kind === "problems" ? false : undefined,
    acknowledged: kind === "unack" ? false : undefined,
  };
  const list = useApi(() => api.alerts(params), [severity, category, kind, offset], 10000);
  const summary = useApi(() => api.alertSummary(), [], 10000);
  const conditions = useApi(() => api.alertConditions(), []);
  const [busy, setBusy] = useState<number | "all" | null>(null);

  async function ack(id: number) {
    setBusy(id);
    try {
      await api.acknowledgeAlert(id);
      await Promise.all([list.reload(), summary.reload()]);
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Failed");
    } finally {
      setBusy(null);
    }
  }
  async function ackAll() {
    setBusy("all");
    try {
      const r = await api.acknowledgeAll();
      toast("success", `${r.acknowledged} alert(s) acknowledged`);
      await Promise.all([list.reload(), summary.reload()]);
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Failed");
    } finally {
      setBusy(null);
    }
  }
  const s = summary.data?.unacknowledged ?? {};

  return (
    <>
      <PageHeader title="Alerts" icon={BellRing} subtitle="State-change alerts with duplicate suppression and recovery notifications"
        actions={<Button icon={CheckCheck} loading={busy === "all"} disabled={!summary.data?.total_unacknowledged} onClick={ackAll}>Acknowledge all</Button>} />

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <StatCard label="Unacknowledged" icon={BellRing} accent="brand" value={summary.data?.total_unacknowledged ?? "—"} onClick={() => { setOffset(0); setKind("unack"); }} />
        <StatCard label="Critical" icon={BellRing} accent="crit" value={s.CRITICAL ?? 0} hint="unacknowledged" onClick={() => { setOffset(0); setSeverity("CRITICAL"); }} />
        <StatCard label="Warning" icon={BellRing} accent="warn" value={s.WARNING ?? 0} hint="unacknowledged" onClick={() => { setOffset(0); setSeverity("WARNING"); }} />
        <StatCard label="Info" icon={BellRing} accent="info" value={s.INFO ?? 0} hint="unacknowledged" onClick={() => { setOffset(0); setSeverity("INFO"); }} />
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2" title="Alert history" bodyClassName="pt-4">
          <div className="mb-4 flex flex-wrap items-center gap-3">
            <Segmented value={kind} ariaLabel="Alert type" onChange={(v) => { setOffset(0); setKind(v); }}
              options={[{ value: "all", label: "All" }, { value: "problems", label: "Problems" }, { value: "recovery", label: "Recoveries" }, { value: "unack", label: "Unacknowledged" }]} />
            <select className="input w-36" value={severity} onChange={(e) => { setOffset(0); setSeverity(e.target.value); }} aria-label="Severity filter">
              <option value="">All severities</option>
              {["CRITICAL", "WARNING", "INFO", "UNKNOWN", "OK"].map((x) => <option key={x} value={x}>{x}</option>)}
            </select>
            <select className="input w-36" value={category} onChange={(e) => { setOffset(0); setCategory(e.target.value); }} aria-label="Category filter">
              <option value="">All categories</option>
              {["availability", "latency", "ssl"].map((x) => <option key={x} value={x}>{x}</option>)}
            </select>
          </div>
          {list.error && <ErrorBanner message={list.error} onRetry={list.reload} />}
          {list.loading && !list.data ? <Spinner /> : !list.data?.items.length ? (
            <EmptyState icon={CheckCircle2} title="No alerts" description="Alerts are generated when a website changes state." />
          ) : (
            <>
              <Table>
                <thead><tr>
                  <th className={th}>Severity</th><th className={th}>Alert</th><th className={th}>Category</th><th className={th}>When</th><th className={cx(th, "text-right")}>Status</th>
                </tr></thead>
                <tbody>
                  {list.data.items.map((a) => (
                    <tr key={a.id} className={cx("hover:bg-ink-850/60", !a.acknowledged && "bg-ink-850/40")}>
                      <td className={td}>
                        <SeverityBadge severity={a.severity} />
                        {a.previous_severity && <div className="mt-1 text-[11px] text-fg-subtle">from {a.previous_severity}</div>}
                      </td>
                      <td className={td}>
                        <div className="flex items-center gap-2 text-sm">{a.is_recovery && <Badge tone="good" icon={CheckCircle2}>Recovery</Badge>}<span className="font-medium">{a.website_name ?? "—"}</span></div>
                        <p className="mt-0.5 max-w-xl text-sm text-fg-muted">{a.message}</p>
                        {a.incident_id && <Link to={`/incidents/${a.incident_id}`} className="text-xs text-brand-400 hover:underline">Incident #{a.incident_id}</Link>}
                      </td>
                      <td className={cx(td, "capitalize text-fg-muted")}>{a.category}</td>
                      <td className={cx(td, "whitespace-nowrap text-xs text-fg-muted")} title={fmtDateTime(a.created_at)}>{timeAgo(a.created_at)}</td>
                      <td className={cx(td, "text-right")}>
                        {a.acknowledged ? <span className="text-xs text-fg-subtle">{a.is_recovery ? "info" : "acknowledged"}</span> : (
                          <Button size="sm" icon={Check} loading={busy === a.id} onClick={() => ack(a.id)}>Acknowledge</Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </Table>
              <Pagination total={list.data.total} limit={LIMIT} offset={offset} onChange={setOffset} />
            </>
          )}
        </Card>

        <Card title="Alert conditions" subtitle="Active rules (edit thresholds in Settings)"
          actions={<Link to="/settings" className="inline-flex items-center gap-1 text-xs text-brand-400 hover:underline"><Settings2 size={12} /> Configure</Link>}>
          {!conditions.data ? <Spinner /> : (
            <div className="space-y-5">
              {(["availability", "latency", "ssl"] as const).map((cat) => (
                <div key={cat}>
                  <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-fg-subtle">{cat}</div>
                  <ul className="space-y-2">
                    {conditions.data![cat].map((c, i) => (
                      <li key={i} className="rounded-lg border border-ink-700 bg-ink-850 p-3 text-sm">
                        <div className="flex items-center justify-between gap-2">
                          <SeverityBadge severity={c.severity} />
                          {c.opens_incident && <Badge tone="crit">opens incident</Badge>}
                        </div>
                        <p className="mt-1.5 text-fg-muted">{c.condition}</p>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
              <p className="rounded-lg bg-brand-500/10 p-3 text-xs text-fg-muted">{conditions.data.deduplication}</p>
              <p className="text-xs text-fg-subtle">Recovery notifications: <b className="text-fg">{conditions.data.recovery_notifications ? "enabled" : "disabled"}</b></p>
            </div>
          )}
        </Card>
      </div>
    </>
  );
}
