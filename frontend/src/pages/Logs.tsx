import { useState } from "react";
import { Link } from "react-router-dom";
import { ChevronDown, ChevronRight, Download, Pause, Play, ScrollText, Search } from "lucide-react";
import { api } from "../lib/api";
import { useApi, useDebounced } from "../lib/hooks";
import { fmtMs } from "../lib/format";
import type { LogEntry } from "../lib/types";
import { Badge, Button, Card, EmptyState, ErrorBanner, PageHeader, Pagination, Segmented, SeverityBadge, Spinner, cx } from "../components/ui";

const LIMIT = 50;
const LEVEL_TONE: Record<string, "info" | "warn" | "crit" | "muted"> = { INFO: "info", WARNING: "warn", ERROR: "crit", DEBUG: "muted" };

function toDocument(l: LogEntry) {
  return {
    "@timestamp": l.timestamp,
    level: l.level,
    event: l.event,
    message: l.message,
    website: l.website_url,
    website_id: l.website_id,
    http_status: l.http_status,
    latency_ms: l.latency_ms,
    ssl_status: l.ssl_status,
    severity: l.severity,
    error: l.error,
    incident_id: l.incident_id,
    extra: l.extra,
  };
}

function LogRow({ l }: { l: LogEntry }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="border-b border-ink-800 last:border-0">
      <button onClick={() => setOpen(!open)} aria-expanded={open}
        className="grid w-full grid-cols-[16px_150px_70px_1fr] items-start gap-3 px-4 py-2.5 text-left hover:bg-ink-850/70 lg:grid-cols-[16px_170px_80px_150px_1fr_110px]">
        {open ? <ChevronDown size={14} className="mt-0.5 text-fg-subtle" /> : <ChevronRight size={14} className="mt-0.5 text-fg-subtle" />}
        <span className="font-mono text-xs text-fg-subtle">{new Date(l.timestamp).toLocaleString(undefined, { month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" })}</span>
        <span><Badge tone={LEVEL_TONE[l.level] ?? "muted"}>{l.level}</Badge></span>
        <span className="hidden truncate font-mono text-xs text-brand-400 lg:block">{l.event}</span>
        <span className={cx("min-w-0 truncate text-sm", l.level === "ERROR" ? "text-[#f7a1a1]" : "text-fg")}>{l.message}</span>
        <span className="hidden text-right text-xs text-fg-subtle lg:block">{l.latency_ms != null ? fmtMs(l.latency_ms) : ""}{l.http_status ? ` · ${l.http_status}` : ""}</span>
      </button>
      {open && (
        <div className="fade-in px-4 pb-4 pl-11">
          <div className="mb-2 flex flex-wrap gap-2 text-xs">
            {l.severity && <SeverityBadge severity={l.severity} />}
            {l.ssl_status && <Badge tone="muted">SSL {l.ssl_status}</Badge>}
            {l.incident_id && <Link className="text-brand-400 hover:underline" to={`/incidents/${l.incident_id}`}>Incident #{l.incident_id}</Link>}
          </div>
          <pre className="overflow-x-auto rounded-lg border border-ink-700 bg-ink-950 p-3 font-mono text-xs leading-relaxed text-fg-muted">
            {JSON.stringify(toDocument(l), null, 2)}
          </pre>
        </div>
      )}
    </li>
  );
}

export default function Logs() {
  const [q, setQ] = useState("");
  const [level, setLevel] = useState("");
  const [event, setEvent] = useState("");
  const [hours, setHours] = useState<number | "">("");
  const [offset, setOffset] = useState(0);
  const [live, setLive] = useState(true);
  const dq = useDebounced(q);
  const params = { q: dq, level, event, hours: hours || undefined };
  const logs = useApi(() => api.logs({ ...params, limit: LIMIT, offset }), [dq, level, event, hours, offset], live && offset === 0 ? 5000 : undefined);
  const events = useApi(() => api.logEvents(), []);
  const eventPrefixes = Array.from(new Set((events.data ?? []).map((e) => e.split(".")[0] + "."))).sort();

  return (
    <>
      <PageHeader title="Logs" icon={ScrollText} subtitle="Structured JSON events — the same documents shipped to Elasticsearch / Logstash"
        actions={<>
          <Button icon={live ? Pause : Play} onClick={() => setLive(!live)}>{live ? "Pause live" : "Resume live"}</Button>
          <a href={api.logExportUrl({ ...params, hours: hours || 24 })} download>
            <Button icon={Download}>Export JSONL</Button>
          </a>
        </>} />

      <Card bodyClassName="p-0">
        <div className="flex flex-col gap-3 border-b border-ink-700 p-4 xl:flex-row xl:items-center">
          <div className="relative flex-1">
            <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-fg-subtle" />
            <input className="input pl-9" placeholder="Search message, URL, error, event…" value={q} onChange={(e) => { setOffset(0); setQ(e.target.value); }} aria-label="Search logs" />
          </div>
          <Segmented value={level} ariaLabel="Level filter" onChange={(v) => { setOffset(0); setLevel(v); }}
            options={[{ value: "", label: "All" }, { value: "INFO", label: "Info" }, { value: "WARNING", label: "Warning" }, { value: "ERROR", label: "Error" }]} />
          <select className="input xl:w-44" value={event} onChange={(e) => { setOffset(0); setEvent(e.target.value); }} aria-label="Event filter">
            <option value="">All events</option>
            {eventPrefixes.map((p) => <option key={p} value={p}>{p}*</option>)}
            {(events.data ?? []).map((e) => <option key={e} value={e}>{e}</option>)}
          </select>
          <select className="input xl:w-36" value={hours} onChange={(e) => { setOffset(0); setHours(e.target.value ? Number(e.target.value) : ""); }} aria-label="Time range">
            <option value="">Any time</option>
            <option value={1}>Last hour</option>
            <option value={24}>Last 24h</option>
            <option value={168}>Last 7 days</option>
          </select>
        </div>
        {logs.error && <div className="p-4"><ErrorBanner message={logs.error} onRetry={logs.reload} /></div>}
        {logs.loading && !logs.data ? <Spinner /> : !logs.data?.items.length ? (
          <EmptyState icon={ScrollText} title="No log entries" description="No structured events match these filters." />
        ) : (
          <>
            <ul>{logs.data.items.map((l) => <LogRow key={l.id} l={l} />)}</ul>
            <div className="px-4 pb-3"><Pagination total={logs.data.total} limit={LIMIT} offset={offset} onChange={setOffset} /></div>
          </>
        )}
      </Card>
    </>
  );
}
