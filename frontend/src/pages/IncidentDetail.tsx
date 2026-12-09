import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  AlertOctagon,
  ArrowLeft,
  BellRing,
  CheckCircle2,
  ClipboardList,
  FileSearch,
  MessageSquare,
  PlayCircle,
  RefreshCcw,
  Siren,
  Trash2,
  Wrench,
  type LucideIcon,
} from "lucide-react";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { fmtDateTime, fmtDuration, timeAgo } from "../lib/format";
import type { IncidentDetail as Detail, IncidentStatus } from "../lib/types";
import {
  Button,
  Card,
  ConfirmDialog,
  ErrorBanner,
  Field,
  IncidentSeverityBadge,
  IncidentStatusBadge,
  SeverityBadge,
  Spinner,
  cx,
} from "../components/ui";
import { useToast } from "../components/toast";

const EVENT_ICON: Record<string, { icon: LucideIcon; tone: string }> = {
  created: { icon: AlertOctagon, tone: "text-crit bg-crit/15" },
  status_change: { icon: RefreshCcw, tone: "text-warn bg-warn/15" },
  note: { icon: MessageSquare, tone: "text-info bg-info/15" },
  recovery: { icon: CheckCircle2, tone: "text-good bg-good/15" },
  rca: { icon: FileSearch, tone: "text-brand-400 bg-brand-500/15" },
  update: { icon: Wrench, tone: "text-fg-muted bg-ink-700" },
};

const NEXT: Record<IncidentStatus, Array<{ to: IncidentStatus; label: string; icon: LucideIcon; variant: "primary" | "secondary" }>> = {
  open: [
    { to: "investigating", label: "Start investigating", icon: PlayCircle, variant: "primary" },
    { to: "resolved", label: "Mark resolved", icon: CheckCircle2, variant: "secondary" },
  ],
  investigating: [
    { to: "resolved", label: "Mark resolved", icon: CheckCircle2, variant: "primary" },
    { to: "open", label: "Back to open", icon: RefreshCcw, variant: "secondary" },
  ],
  resolved: [
    { to: "closed", label: "Close incident", icon: ClipboardList, variant: "primary" },
    { to: "investigating", label: "Re-investigate", icon: RefreshCcw, variant: "secondary" },
  ],
  closed: [{ to: "open", label: "Re-open", icon: RefreshCcw, variant: "secondary" }],
};

function RcaForm({ incident, onSaved }: { incident: Detail; onSaved: (d: Detail) => void }) {
  const toast = useToast();
  const [form, setForm] = useState({ root_cause: "", corrective_actions: "", resolution_notes: "" });
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setForm({
      root_cause: incident.root_cause ?? "",
      corrective_actions: incident.corrective_actions ?? "",
      resolution_notes: incident.resolution_notes ?? "",
    });
  }, [incident.id, incident.root_cause, incident.corrective_actions, incident.resolution_notes]);
  const dirty =
    form.root_cause !== (incident.root_cause ?? "") ||
    form.corrective_actions !== (incident.corrective_actions ?? "") ||
    form.resolution_notes !== (incident.resolution_notes ?? "");
  async function save() {
    setBusy(true);
    try {
      const changes: Record<string, string> = {};
      (Object.keys(form) as Array<keyof typeof form>).forEach((k) => {
        if (form[k] !== ((incident[k] as string | null) ?? "")) changes[k] = form[k];
      });
      onSaved(await api.updateIncident(incident.id, changes));
      toast("success", "Root cause analysis saved");
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Save failed");
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card title={<span className="flex items-center gap-2"><FileSearch size={15} /> Root cause analysis</span>}
      subtitle="Document what happened, why, and what prevents recurrence"
      actions={<Button size="sm" variant="primary" disabled={!dirty} loading={busy} onClick={save}>Save RCA</Button>}>
      <div className="space-y-4">
        <Field label="Root cause">
          <textarea className="input min-h-24" value={form.root_cause} onChange={(e) => setForm({ ...form, root_cause: e.target.value })}
            placeholder="e.g. Upstream database connection pool exhausted after deploy 2024.11.3" />
        </Field>
        <Field label="Corrective actions">
          <textarea className="input min-h-20" value={form.corrective_actions} onChange={(e) => setForm({ ...form, corrective_actions: e.target.value })}
            placeholder="e.g. Raised pool size, added alert on pool saturation, rollback runbook updated" />
        </Field>
        <Field label="Resolution notes">
          <textarea className="input min-h-20" value={form.resolution_notes} onChange={(e) => setForm({ ...form, resolution_notes: e.target.value })}
            placeholder="How service was restored" />
        </Field>
      </div>
    </Card>
  );
}

export default function IncidentDetail() {
  const { id } = useParams();
  const iid = Number(id);
  const navigate = useNavigate();
  const toast = useToast();
  const inc = useApi(() => api.incident(iid), [iid], 10000);
  const [note, setNote] = useState("");
  const [author, setAuthor] = useState(() => localStorage.getItem("pw-author") ?? "on-call engineer");
  const [busy, setBusy] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const d = inc.data;

  async function transition(to: IncidentStatus) {
    setBusy(to);
    try {
      await api.updateIncident(iid, { status: to, author });
      await inc.reload();
      toast("success", `Incident moved to ${to}`);
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Update failed");
    } finally {
      setBusy(null);
    }
  }

  async function changeSeverity(severity: string) {
    try {
      await api.updateIncident(iid, { severity, author });
      await inc.reload();
      toast("success", `Severity set to ${severity}`);
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Update failed");
    }
  }

  async function addNote(e: React.FormEvent) {
    e.preventDefault();
    if (!note.trim()) return;
    setBusy("note");
    try {
      localStorage.setItem("pw-author", author);
      await api.addIncidentNote(iid, note.trim(), author.trim() || "operator");
      setNote("");
      await inc.reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not add note");
    } finally {
      setBusy(null);
    }
  }

  async function remove() {
    try {
      await api.deleteIncident(iid);
      toast("success", `Incident #${iid} deleted`);
      navigate("/incidents");
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Delete failed");
    }
  }

  if (inc.error) return <ErrorBanner message={inc.error} onRetry={inc.reload} />;
  if (!d) return <Spinner />;

  const facts: Array<[string, React.ReactNode]> = [
    ["Website", d.website_id ? <Link to={`/websites/${d.website_id}`} className="text-brand-400 hover:underline">{d.website_name}</Link> : "—"],
    ["Category", <span className="capitalize">{d.category}</span>],
    ["Started", fmtDateTime(d.started_at)],
    ["Acknowledged", d.acknowledged_at ? fmtDateTime(d.acknowledged_at) : "—"],
    ["Recovered / resolved", d.resolved_at ? fmtDateTime(d.resolved_at) : <span className="text-[#f26b6c]">ongoing</span>],
    ["Closed", d.closed_at ? fmtDateTime(d.closed_at) : "—"],
    ["Duration", fmtDuration(d.duration_seconds)],
    ["Origin", d.auto_created ? "Automatic (monitoring)" : "Declared manually"],
  ];

  return (
    <>
      <Link to="/incidents" className="mb-4 inline-flex items-center gap-1.5 text-sm text-fg-muted hover:text-fg"><ArrowLeft size={15} /> Incidents</Link>

      <div className="card mb-6 overflow-hidden">
        <div className={cx("h-1 w-full", d.status === "open" ? "bg-crit" : d.status === "investigating" ? "bg-warn" : "bg-good")} />
        <div className="flex flex-col gap-4 p-5 lg:flex-row lg:items-start lg:justify-between">
          <div className="flex items-start gap-3">
            <div className="grid h-11 w-11 shrink-0 place-items-center rounded-xl border border-ink-600 bg-ink-800 text-crit"><Siren size={21} /></div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-xl font-semibold tracking-tight">#{d.id} {d.title}</h1>
                <IncidentStatusBadge status={d.status} />
                <IncidentSeverityBadge severity={d.severity} />
              </div>
              {d.description && <p className="mt-1 max-w-3xl text-sm text-fg-muted">{d.description}</p>}
              <p className="mt-1 text-xs text-fg-subtle">Opened {timeAgo(d.started_at)} · {d.resolved_at ? `resolved after ${fmtDuration(d.duration_seconds)}` : `ongoing for ${fmtDuration(d.duration_seconds)}`}</p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {NEXT[d.status].map((n) => (
              <Button key={n.to} variant={n.variant} icon={n.icon} loading={busy === n.to} onClick={() => transition(n.to)}>{n.label}</Button>
            ))}
            {d.status === "closed" && <Button variant="danger" icon={Trash2} onClick={() => setConfirmDelete(true)}>Delete</Button>}
          </div>
        </div>
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="space-y-6 xl:col-span-2">
          <Card title="Timeline" subtitle="Every state change, recovery, note and RCA update">
            <ol className="relative space-y-5 border-l border-ink-700 pl-6">
              {d.events.map((ev) => {
                const meta = EVENT_ICON[ev.event_type] ?? EVENT_ICON.update;
                return (
                  <li key={ev.id} className="relative">
                    <span className={cx("absolute -left-[37px] grid h-7 w-7 place-items-center rounded-full ring-4 ring-ink-900", meta.tone)}>
                      <meta.icon size={14} />
                    </span>
                    <div className="flex flex-wrap items-baseline gap-x-2 text-xs text-fg-subtle">
                      <span className="font-medium capitalize text-fg-muted">{ev.event_type.replace("_", " ")}</span>
                      <span>· {ev.author}</span>
                      <span title={fmtDateTime(ev.created_at)}>· {fmtDateTime(ev.created_at)}</span>
                    </div>
                    <p className="mt-1 whitespace-pre-wrap text-sm text-fg">{ev.message}</p>
                  </li>
                );
              })}
            </ol>
            <form onSubmit={addNote} className="mt-6 space-y-2 border-t border-ink-700 pt-4">
              <div className="flex gap-2">
                <input className="input max-w-[200px]" value={author} onChange={(e) => setAuthor(e.target.value)} aria-label="Your name" placeholder="Your name" />
                <input className="input flex-1" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Add an investigation note…" aria-label="Investigation note" />
                <Button type="submit" variant="primary" icon={MessageSquare} loading={busy === "note"} disabled={!note.trim()}>Add note</Button>
              </div>
            </form>
          </Card>
          <RcaForm incident={d} onSaved={() => inc.reload()} />
        </div>

        <div className="space-y-6">
          <Card title="Details">
            <dl className="space-y-2.5 text-sm">
              {facts.map(([k, v]) => (
                <div key={k} className="flex justify-between gap-4"><dt className="text-fg-muted">{k}</dt><dd className="text-right">{v}</dd></div>
              ))}
              <div className="flex items-center justify-between gap-4 pt-1">
                <dt className="text-fg-muted">Severity</dt>
                <dd>
                  <select className="input w-32 py-1 text-xs" value={d.severity} onChange={(e) => changeSeverity(e.target.value)} aria-label="Change severity">
                    {["critical", "high", "medium", "low"].map((s) => <option key={s} value={s}>{s}</option>)}
                  </select>
                </dd>
              </div>
            </dl>
          </Card>
          <Card title={<span className="flex items-center gap-2"><BellRing size={15} /> Linked alerts</span>} bodyClassName="p-0">
            {!d.alerts.length ? <p className="px-5 py-4 text-sm text-fg-subtle">No alerts linked to this incident.</p> : (
              <ul className="divide-y divide-ink-800">
                {d.alerts.map((a) => (
                  <li key={a.id} className="px-5 py-3">
                    <div className="flex items-center justify-between gap-2"><SeverityBadge severity={a.severity} /><span className="text-xs text-fg-subtle">{timeAgo(a.created_at)}</span></div>
                    <p className="mt-1.5 text-sm text-fg-muted">{a.message}</p>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
      <ConfirmDialog open={confirmDelete} title="Delete incident?" danger confirmLabel="Delete" onClose={() => setConfirmDelete(false)} onConfirm={remove}
        message="This permanently removes the incident and its timeline." />
    </>
  );
}
