import { useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, RefreshCw, Search, ShieldAlert, ShieldCheck, ShieldX } from "lucide-react";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { fmtDate, timeAgo } from "../lib/format";
import type { SSLCertificate, SSLInspection } from "../lib/types";
import { Button, Card, EmptyState, ErrorBanner, PageHeader, SeverityBadge, Spinner, StatCard, Table, cx, td, th } from "../components/ui";
import { useToast } from "../components/toast";

function DaysBar({ days, info }: { days: number | null; info: number }) {
  if (days === null) return <span className="text-fg-subtle">—</span>;
  const pct = Math.max(0, Math.min(100, (days / 90) * 100));
  const tone = days <= 7 ? "bg-crit" : days <= 15 ? "bg-warn" : days <= info ? "bg-info" : "bg-good";
  return (
    <div className="w-36">
      <div className="mb-1 text-sm font-semibold tabular-nums">{days < 0 ? `Expired ${-days}d ago` : `${days} days`}</div>
      <div className="h-1.5 overflow-hidden rounded-full bg-ink-700"><div className={cx("h-full rounded-full", tone)} style={{ width: `${days < 0 ? 100 : pct}%` }} /></div>
    </div>
  );
}

function Inspector() {
  const toast = useToast();
  const [host, setHost] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<SSLInspection | null>(null);
  async function run(e: React.FormEvent) {
    e.preventDefault();
    if (!host.trim()) return;
    setBusy(true);
    setResult(null);
    try {
      setResult(await api.inspectSSL(host.trim()));
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Inspection failed");
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card title="Inspect any certificate" subtitle="One-off TLS inspection of a hostname (not saved as a monitor)">
      <form onSubmit={run} className="flex gap-2">
        <div className="relative flex-1">
          <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-fg-subtle" />
          <input className="input pl-9 font-mono" placeholder="example.com" value={host} onChange={(e) => setHost(e.target.value)} aria-label="Hostname to inspect" />
        </div>
        <Button type="submit" variant="primary" loading={busy}>Inspect</Button>
      </form>
      {result && (
        <dl className="fade-in mt-4 grid grid-cols-1 gap-x-6 gap-y-2 rounded-lg border border-ink-700 bg-ink-850 p-4 text-sm sm:grid-cols-2">
          <div className="flex items-center justify-between sm:col-span-2"><dt className="font-mono text-fg">{result.hostname}:{result.port}</dt><dd><SeverityBadge severity={result.status} /></dd></div>
          <div className="flex justify-between"><dt className="text-fg-muted">Issuer</dt><dd className="text-right">{result.issuer ?? "—"}</dd></div>
          <div className="flex justify-between"><dt className="text-fg-muted">Subject</dt><dd className="text-right">{result.subject ?? "—"}</dd></div>
          <div className="flex justify-between"><dt className="text-fg-muted">Valid from</dt><dd>{fmtDate(result.not_before)}</dd></div>
          <div className="flex justify-between"><dt className="text-fg-muted">Expires</dt><dd>{fmtDate(result.not_after)}</dd></div>
          <div className="flex justify-between"><dt className="text-fg-muted">Days remaining</dt><dd className="font-semibold">{result.days_remaining ?? "—"}</dd></div>
          <div className="flex justify-between"><dt className="text-fg-muted">Trusted</dt><dd>{result.is_trusted ? "Yes" : "No"}</dd></div>
          {result.san.length > 0 && <div className="sm:col-span-2"><dt className="text-fg-muted">SANs</dt><dd className="mt-1 font-mono text-xs text-fg-subtle">{result.san.slice(0, 12).join(", ")}{result.san.length > 12 ? ` +${result.san.length - 12} more` : ""}</dd></div>}
          {result.error && <div className="rounded bg-crit/10 px-3 py-2 text-xs text-[#f7a1a1] sm:col-span-2">{result.error}</div>}
        </dl>
      )}
    </Card>
  );
}

export default function SSL() {
  const toast = useToast();
  const certs = useApi(() => api.certificates(), [], 30000);
  const settings = useApi(() => api.settings(), []);
  const [refreshing, setRefreshing] = useState<number | null>(null);
  const info = settings.data?.ssl_info_days ?? 30;
  const list = certs.data ?? [];
  const expiring = list.filter((c) => c.days_remaining !== null && c.days_remaining <= info && !c.is_expired);
  const invalid = list.filter((c) => c.is_expired || !c.is_trusted);
  const healthy = list.filter((c) => c.status === "OK");

  async function refresh(c: SSLCertificate) {
    setRefreshing(c.website_id);
    try {
      const r = await api.refreshCertificate(c.website_id);
      toast(r.status === "OK" ? "success" : "info", `${r.hostname}: ${r.status}, ${r.days_remaining ?? "?"} days remaining`);
      await certs.reload();
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Refresh failed");
    } finally {
      setRefreshing(null);
    }
  }

  return (
    <>
      <PageHeader title="SSL Certificates" icon={ShieldCheck}
        subtitle={`Certificate expiry and trust for monitored HTTPS endpoints · alerts at ${info} / ${settings.data?.ssl_warning_days ?? 15} / ${settings.data?.ssl_critical_days ?? 7} days`} />

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <StatCard label="Certificates" icon={ShieldCheck} value={list.length} hint="inspected endpoints" />
        <StatCard label="Healthy" icon={ShieldCheck} accent="good" value={healthy.length} hint={`> ${info} days, trusted`} />
        <StatCard label="Expiring soon" icon={AlertTriangle} accent="warn" value={expiring.length} hint={`≤ ${info} days`} />
        <StatCard label="Expired / invalid" icon={ShieldX} accent="crit" value={invalid.length} hint="untrusted or expired" />
      </div>

      {(expiring.length > 0 || invalid.length > 0) && (
        <div className="mt-6 space-y-2">
          {[...invalid, ...expiring.filter((c) => !invalid.includes(c))].map((c) => (
            <div key={c.id} role="alert" className={cx("flex items-center gap-3 rounded-xl border px-4 py-3 text-sm",
              c.status === "CRITICAL" ? "border-crit/40 bg-crit/10 text-[#f7a1a1]" : c.status === "WARNING" ? "border-warn/40 bg-warn/10 text-warn" : "border-info/40 bg-info/10 text-[#9dc8f7]")}>
              <ShieldAlert size={17} className="shrink-0" />
              <span className="flex-1">
                <b>{c.website_name ?? c.hostname}</b> —{" "}
                {c.is_expired ? `certificate expired ${-(c.days_remaining ?? 0)} days ago` : !c.is_trusted ? `certificate not trusted (${c.error ?? "verification failed"})` : `certificate expires in ${c.days_remaining} days (${fmtDate(c.not_after)})`}
              </span>
              <SeverityBadge severity={c.status} />
            </div>
          ))}
        </div>
      )}

      <Card className="mt-6" title="Monitored certificates" bodyClassName="pt-2">
        {certs.error && <ErrorBanner message={certs.error} onRetry={certs.reload} />}
        {certs.loading && !certs.data ? <Spinner /> : !list.length ? (
          <EmptyState icon={ShieldCheck} title="No certificates yet" description="Certificates are inspected automatically for https:// websites with SSL monitoring enabled." />
        ) : (
          <Table>
            <thead><tr>
              <th className={th}>Domain</th><th className={th}>Issuer</th><th className={th}>Expiry date</th>
              <th className={th}>Remaining</th><th className={th}>Health</th><th className={th}>Checked</th><th className={cx(th, "text-right")}>Action</th>
            </tr></thead>
            <tbody>
              {list.map((c) => (
                <tr key={c.id} className="hover:bg-ink-850/60">
                  <td className={td}>
                    <Link to={`/websites/${c.website_id}`} className="font-medium hover:text-brand-400">{c.hostname}</Link>
                    <div className="text-xs text-fg-subtle">{c.website_name}</div>
                  </td>
                  <td className={cx(td, "max-w-[240px] text-sm text-fg-muted")}>{c.issuer ?? "—"}{!c.is_trusted && <div className="text-xs text-[#f26b6c]">untrusted</div>}</td>
                  <td className={cx(td, "whitespace-nowrap")}>{fmtDate(c.not_after)}</td>
                  <td className={td}><DaysBar days={c.days_remaining} info={info} /></td>
                  <td className={td}><SeverityBadge severity={c.status} /></td>
                  <td className={cx(td, "text-xs text-fg-subtle")}>{timeAgo(c.checked_at)}</td>
                  <td className={cx(td, "text-right")}>
                    <Button size="sm" variant="ghost" icon={RefreshCw} loading={refreshing === c.website_id} onClick={() => refresh(c)}>Re-inspect</Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>

      <div className="mt-6"><Inspector /></div>
    </>
  );
}
