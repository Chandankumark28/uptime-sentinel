import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Plus, Search, Siren } from "lucide-react";
import { api } from "../lib/api";
import { useApi, useDebounced } from "../lib/hooks";
import { fmtDateTime, fmtDuration, timeAgo } from "../lib/format";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Field,
  IncidentSeverityBadge,
  IncidentStatusBadge,
  Modal,
  PageHeader,
  Pagination,
  Segmented,
  Spinner,
  Table,
  cx,
  td,
  th,
} from "../components/ui";
import { useToast } from "../components/toast";

const STATUS_OPTS = [
  { value: "", label: "All" },
  { value: "open,investigating", label: "Active" },
  { value: "open", label: "Open" },
  { value: "investigating", label: "Investigating" },
  { value: "resolved", label: "Resolved" },
  { value: "closed", label: "Closed" },
];
const SEVERITIES = ["critical", "high", "medium", "low"];
const LIMIT = 20;

function NewIncident({ open, onClose }: { open: boolean; onClose: () => void }) {
  const toast = useToast();
  const navigate = useNavigate();
  const sites = useApi(() => api.websites(), [open]);
  const [form, setForm] = useState({ title: "", description: "", website_id: "", severity: "medium", category: "other" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function submit() {
    if (form.title.trim().length < 3) {
      setError("Title must be at least 3 characters");
      return;
    }
    setBusy(true);
    try {
      const inc = await api.createIncident({
        title: form.title.trim(), description: form.description.trim() || undefined,
        website_id: form.website_id ? Number(form.website_id) : null, severity: form.severity, category: form.category,
      });
      toast("success", `Incident #${inc.id} declared`);
      navigate(`/incidents/${inc.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed");
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal open={open} onClose={onClose} title="Declare incident" footer={<>
      <Button variant="ghost" onClick={onClose}>Cancel</Button>
      <Button variant="primary" loading={busy} onClick={submit}>Declare incident</Button>
    </>}>
      <div className="space-y-4">
        {error && <div role="alert" className="rounded-lg bg-crit/10 px-3 py-2 text-sm text-[#f7a1a1]">{error}</div>}
        <Field label="Title"><input className="input" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="Checkout API returning errors" /></Field>
        <Field label="Description"><textarea className="input min-h-24" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
        <div className="grid grid-cols-3 gap-3">
          <Field label="Website">
            <select className="input" value={form.website_id} onChange={(e) => setForm({ ...form, website_id: e.target.value })}>
              <option value="">None</option>
              {sites.data?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </Field>
          <Field label="Severity">
            <select className="input" value={form.severity} onChange={(e) => setForm({ ...form, severity: e.target.value })}>
              {SEVERITIES.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </Field>
          <Field label="Category">
            <select className="input" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>
              {["availability", "ssl", "latency", "infrastructure", "other"].map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </Field>
        </div>
      </div>
    </Modal>
  );
}

export default function Incidents() {
  const [params, setParams] = useSearchParams();
  const status = params.get("status") ?? "";
  const [severity, setSeverity] = useState<string[]>([]);
  const [category, setCategory] = useState("");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [newOpen, setNewOpen] = useState(false);
  const dq = useDebounced(q);
  const list = useApi(
    () => api.incidents({ status, severity: severity.join(","), category, q: dq, limit: LIMIT, offset }),
    [status, severity.join(","), category, dq, offset],
    15000,
  );

  const toggleSeverity = (s: string) => { setOffset(0); setSeverity((cur) => (cur.includes(s) ? cur.filter((x) => x !== s) : [...cur, s])); };

  return (
    <>
      <PageHeader title="Incidents" icon={Siren} subtitle="Automatically opened on failures, resolved on recovery — with timeline, RCA and corrective actions"
        actions={<Button variant="primary" icon={Plus} onClick={() => setNewOpen(true)}>Declare incident</Button>} />

      <Card bodyClassName="pt-4">
        <div className="mb-4 flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
          <div className="flex flex-wrap items-center gap-3">
            <Segmented value={status} options={STATUS_OPTS} ariaLabel="Status filter"
              onChange={(v) => { setOffset(0); if (v) params.set("status", v); else params.delete("status"); setParams(params, { replace: true }); }} />
            <div className="flex gap-1.5" role="group" aria-label="Severity filter">
              {SEVERITIES.map((s) => (
                <button key={s} onClick={() => toggleSeverity(s)} aria-pressed={severity.includes(s)}
                  className={cx("rounded-full border px-2.5 py-1 text-xs capitalize transition",
                    severity.includes(s) ? "border-brand-500 bg-brand-500/15 text-fg" : "border-ink-600 text-fg-muted hover:text-fg")}>
                  {s}
                </button>
              ))}
            </div>
            <select className="input w-40" value={category} onChange={(e) => { setOffset(0); setCategory(e.target.value); }} aria-label="Category filter">
              <option value="">All categories</option>
              {["availability", "ssl", "latency", "infrastructure", "other"].map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </div>
          <div className="relative w-full xl:max-w-xs">
            <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-fg-subtle" />
            <input className="input pl-9" placeholder="Search incidents…" value={q} onChange={(e) => { setOffset(0); setQ(e.target.value); }} aria-label="Search incidents" />
          </div>
        </div>

        {list.error && <ErrorBanner message={list.error} onRetry={list.reload} />}
        {list.loading && !list.data ? <Spinner /> : !list.data?.items.length ? (
          <EmptyState icon={Siren} title="No incidents found" description="Incidents appear here automatically when monitoring detects a failure." />
        ) : (
          <>
            <Table>
              <thead><tr>
                <th className={th}>Incident</th><th className={th}>Severity</th><th className={th}>Status</th>
                <th className={th}>Category</th><th className={th}>Started</th><th className={cx(th, "text-right")}>Duration</th>
              </tr></thead>
              <tbody>
                {list.data.items.map((i) => (
                  <tr key={i.id} className="hover:bg-ink-850/60">
                    <td className={td}>
                      <Link to={`/incidents/${i.id}`} className="font-medium hover:text-brand-400">#{i.id} {i.title}</Link>
                      <div className="flex items-center gap-2 text-xs text-fg-subtle">
                        {i.website_name ?? "No website"} {!i.auto_created && <Badge tone="brand">manual</Badge>}
                      </div>
                    </td>
                    <td className={td}><IncidentSeverityBadge severity={i.severity} /></td>
                    <td className={td}><IncidentStatusBadge status={i.status} /></td>
                    <td className={cx(td, "capitalize text-fg-muted")}>{i.category}</td>
                    <td className={cx(td, "whitespace-nowrap text-xs text-fg-muted")} title={fmtDateTime(i.started_at)}>{timeAgo(i.started_at)}</td>
                    <td className={cx(td, "text-right tabular-nums")}>{fmtDuration(i.duration_seconds)}{!i.resolved_at && <div className="text-xs text-[#f26b6c]">ongoing</div>}</td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pagination total={list.data.total} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </Card>
      <NewIncident open={newOpen} onClose={() => setNewOpen(false)} />
    </>
  );
}
