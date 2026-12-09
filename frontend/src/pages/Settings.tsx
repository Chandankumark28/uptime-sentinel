import { useEffect, useState } from "react";
import { CheckCircle2, CircleDashed, Plug, RotateCcw, Save, Settings as SettingsIcon } from "lucide-react";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import type { MonitoringSettings } from "../lib/types";
import { Badge, Button, Card, ErrorBanner, Field, PageHeader, Spinner, Toggle } from "../components/ui";
import { useToast } from "../components/toast";

const INTEGRATION_LABELS: Record<string, string> = {
  database: "Database",
  json_logging: "Structured JSON log file",
  elasticsearch: "Elasticsearch",
  logstash: "Logstash",
  kibana: "Kibana",
  grafana: "Grafana / Prometheus",
  azure_blob: "Azure Blob Storage archival",
  gcp_probe: "Google Cloud external probe",
  aws_ec2_agent: "AWS EC2 host agent",
};

export default function Settings() {
  const toast = useToast();
  const remote = useApi(() => api.settings(), []);
  const integrations = useApi(() => api.integrations(), [], 30000);
  const info = useApi(() => api.health(), [], 15000);
  const [form, setForm] = useState<MonitoringSettings | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (remote.data) setForm(remote.data);
  }, [remote.data]);

  if (remote.error) return <ErrorBanner message={remote.error} onRetry={remote.reload} />;
  if (!form || !remote.data) return <Spinner />;

  const set = <K extends keyof MonitoringSettings>(k: K, v: MonitoringSettings[K]) => setForm({ ...form, [k]: v });
  const num = <K extends keyof MonitoringSettings>(k: K) => ({
    type: "number",
    className: "input",
    value: String(form[k]),
    onChange: (e: React.ChangeEvent<HTMLInputElement>) => set(k, Number(e.target.value) as MonitoringSettings[K]),
  });
  const changes = (Object.keys(form) as Array<keyof MonitoringSettings>).filter((k) => form[k] !== remote.data![k]);

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const payload: Partial<MonitoringSettings> = {};
      changes.forEach((k) => ((payload as Record<string, unknown>)[k] = form![k]));
      const updated = await api.updateSettings(payload);
      await remote.reload();
      setForm(updated);
      toast("success", `Saved ${changes.length} setting(s)`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <PageHeader title="Settings" icon={SettingsIcon} subtitle="Monitoring intervals, timeouts, alert thresholds, logging and integrations"
        actions={<>
          <Button icon={RotateCcw} disabled={!changes.length} onClick={() => { setForm(remote.data!); setError(null); }}>Discard</Button>
          <Button variant="primary" icon={Save} loading={saving} disabled={!changes.length} onClick={save}>
            Save{changes.length ? ` (${changes.length})` : ""}
          </Button>
        </>} />
      {error && <div className="mb-4"><ErrorBanner message={error} /></div>}

      <div className="grid gap-6 xl:grid-cols-2">
        <Card title="Monitoring" subtitle="Defaults applied to newly added websites">
          <div className="grid grid-cols-2 gap-4">
            <Field label="Default check interval (seconds)" hint="10 – 86400"><input {...num("default_interval_seconds")} min={10} /></Field>
            <Field label="Default timeout (seconds)" hint="1 – 120"><input {...num("default_timeout_seconds")} min={1} step="0.5" /></Field>
            <Field label="Failures before incident" hint="Consecutive failed checks"><input {...num("failures_before_incident")} min={1} max={20} /></Field>
            <Field label="Data retention (days)" hint="Results & logs older are purged"><input {...num("retention_days")} min={1} /></Field>
          </div>
          <div className="mt-4 border-t border-ink-700 pt-3">
            <Toggle label="Pause scheduler" description="Stop all automatic background checks (manual checks still work)" checked={form.scheduler_paused} onChange={(v) => set("scheduler_paused", v)} />
          </div>
        </Card>

        <Card title="Alert thresholds" subtitle="Nagios-style OK / INFO / WARNING / CRITICAL levels">
          <div className="grid grid-cols-2 gap-4">
            <Field label="Latency WARNING (ms)"><input {...num("latency_warning_ms")} min={10} /></Field>
            <Field label="Latency CRITICAL (ms)"><input {...num("latency_critical_ms")} min={10} /></Field>
          </div>
          <div className="mt-4 grid grid-cols-3 gap-4">
            <Field label="SSL INFO (days)"><input {...num("ssl_info_days")} min={1} /></Field>
            <Field label="SSL WARNING (days)"><input {...num("ssl_warning_days")} min={1} /></Field>
            <Field label="SSL CRITICAL (days)"><input {...num("ssl_critical_days")} min={0} /></Field>
          </div>
          <div className="mt-4 space-y-2 border-t border-ink-700 pt-3">
            <Toggle label="Recovery notifications" description="Send an OK alert when a failing check recovers" checked={form.alert_on_recovery} onChange={(v) => set("alert_on_recovery", v)} />
            <Toggle label="Incident on SSL critical" description="Open incidents for expired / untrusted / near-expiry certificates" checked={form.incident_on_ssl_critical} onChange={(v) => set("incident_on_ssl_critical", v)} />
            <Toggle label="Incident on latency critical" description="Open incidents when response time is CRITICAL" checked={form.incident_on_latency_critical} onChange={(v) => set("incident_on_latency_critical", v)} />
          </div>
        </Card>

        <Card title="Logging" subtitle="Structured JSON logging pipeline">
          <div className="grid grid-cols-2 gap-4">
            <Field label="Log level">
              <select className="input" value={form.log_level} onChange={(e) => set("log_level", e.target.value as MonitoringSettings["log_level"])}>
                {["DEBUG", "INFO", "WARNING", "ERROR"].map((l) => <option key={l}>{l}</option>)}
              </select>
            </Field>
          </div>
          <div className="mt-4">
            <Toggle label="Log every check" description="Store a structured event per check (failures are always logged)" checked={form.log_check_events} onChange={(v) => set("log_check_events", v)} />
          </div>
          {info.data && (
            <dl className="mt-4 space-y-1.5 border-t border-ink-700 pt-3 text-xs">
              <div className="flex justify-between"><dt className="text-fg-subtle">Database</dt><dd>{info.data.database.dialect} {info.data.database.ok ? "· healthy" : "· error"}</dd></div>
              <div className="flex justify-between"><dt className="text-fg-subtle">Scheduler</dt><dd>{info.data.scheduler.running ? "running" : "stopped"} · {info.data.scheduler.checks_run} checks since start</dd></div>
            </dl>
          )}
        </Card>

        <Card title={<span className="flex items-center gap-2"><Plug size={15} /> Integrations</span>}
          subtitle="Configured through environment variables (.env) — see README for how to enable each" bodyClassName="p-0">
          {!integrations.data ? <Spinner /> : (
            <ul className="divide-y divide-ink-800">
              {Object.entries(integrations.data).map(([key, s]) => (
                <li key={key} className="flex items-start justify-between gap-3 px-5 py-3">
                  <div className="min-w-0">
                    <div className="text-sm font-medium">{INTEGRATION_LABELS[key] ?? key}</div>
                    <div className="truncate text-xs text-fg-subtle" title={s.detail}>{s.detail}</div>
                  </div>
                  {s.configured ? <Badge tone="good" icon={CheckCircle2}>Active</Badge> : <Badge tone="muted" icon={CircleDashed}>Not configured</Badge>}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}
