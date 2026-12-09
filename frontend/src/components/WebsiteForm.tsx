import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { Website, WebsiteInput } from "../lib/types";
import { Button, Field, Modal, Toggle } from "./ui";
import { useToast } from "./toast";

const blank: WebsiteInput = {
  name: "",
  url: "https://",
  interval_seconds: null,
  timeout_seconds: null,
  expected_status: null,
  check_ssl: true,
  is_active: true,
  latency_warning_ms: null,
  latency_critical_ms: null,
  tags: "",
};

function numOrNull(v: string): number | null {
  if (v.trim() === "") return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}

export function WebsiteForm({ open, website, onClose, onSaved }: {
  open: boolean;
  website?: Website | null;
  onClose: () => void;
  onSaved: (w: Website) => void;
}) {
  const toast = useToast();
  const [form, setForm] = useState<WebsiteInput>(blank);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setError(null);
    setForm(
      website
        ? {
            name: website.name,
            url: website.url,
            interval_seconds: website.interval_seconds,
            timeout_seconds: website.timeout_seconds,
            expected_status: website.expected_status,
            check_ssl: website.check_ssl,
            is_active: website.is_active,
            latency_warning_ms: website.latency_warning_ms,
            latency_critical_ms: website.latency_critical_ms,
            tags: website.tags ?? "",
          }
        : blank,
    );
  }, [open, website]);

  const set = <K extends keyof WebsiteInput>(k: K, v: WebsiteInput[K]) => setForm((f) => ({ ...f, [k]: v }));

  function validate(): string | null {
    if (!form.name.trim()) return "Name is required";
    try {
      const u = new URL(form.url);
      if (!["http:", "https:"].includes(u.protocol)) return "URL must start with http:// or https://";
    } catch {
      return "Enter a valid URL, e.g. https://example.com";
    }
    if (form.latency_warning_ms && form.latency_critical_ms && form.latency_warning_ms >= form.latency_critical_ms) {
      return "Latency warning threshold must be lower than the critical threshold";
    }
    return null;
  }

  async function submit(e?: React.FormEvent) {
    e?.preventDefault();
    const problem = validate();
    if (problem) {
      setError(problem);
      return;
    }
    setSaving(true);
    setError(null);
    const payload = { ...form, name: form.name.trim(), url: form.url.trim(), tags: form.tags?.trim() || null };
    try {
      const saved = website ? await api.updateWebsite(website.id, payload) : await api.createWebsite(payload);
      toast("success", website ? `Updated ${saved.name}` : `Now monitoring ${saved.name}`);
      onSaved(saved);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={website ? `Edit ${website.name}` : "Add website"}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={saving} onClick={() => submit()}>{website ? "Save changes" : "Start monitoring"}</Button>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-4">
        {error && <div role="alert" className="rounded-lg border border-crit/40 bg-crit/10 px-3 py-2 text-sm text-[#f7a1a1]">{error}</div>}
        <Field label="Name">
          <input className="input" value={form.name} onChange={(e) => set("name", e.target.value)} placeholder="Marketing site" autoFocus />
        </Field>
        <Field label="URL" hint="Full URL including http:// or https://">
          <input className="input font-mono" value={form.url} onChange={(e) => set("url", e.target.value)} placeholder="https://example.com/health" />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Check interval (s)" hint="Blank = default from Settings">
            <input className="input" type="number" min={10} value={form.interval_seconds ?? ""} onChange={(e) => set("interval_seconds", numOrNull(e.target.value))} />
          </Field>
          <Field label="Timeout (s)" hint="Blank = default">
            <input className="input" type="number" min={1} step="0.5" value={form.timeout_seconds ?? ""} onChange={(e) => set("timeout_seconds", numOrNull(e.target.value))} />
          </Field>
          <Field label="Expected status" hint="Blank = any 2xx/3xx">
            <input className="input" type="number" min={100} max={599} value={form.expected_status ?? ""} onChange={(e) => set("expected_status", numOrNull(e.target.value))} />
          </Field>
          <Field label="Tags" hint="Comma separated">
            <input className="input" value={form.tags ?? ""} onChange={(e) => set("tags", e.target.value)} placeholder="prod, api" />
          </Field>
          <Field label="Latency warning (ms)" hint="Blank = global threshold">
            <input className="input" type="number" min={10} value={form.latency_warning_ms ?? ""} onChange={(e) => set("latency_warning_ms", numOrNull(e.target.value))} />
          </Field>
          <Field label="Latency critical (ms)" hint="Blank = global threshold">
            <input className="input" type="number" min={10} value={form.latency_critical_ms ?? ""} onChange={(e) => set("latency_critical_ms", numOrNull(e.target.value))} />
          </Field>
        </div>
        <div className="space-y-2 rounded-lg border border-ink-700 bg-ink-850 p-3">
          <Toggle label="Monitor SSL certificate" description="Inspect expiry, issuer and trust for https:// URLs" checked={form.check_ssl} onChange={(v) => set("check_ssl", v)} />
          <Toggle label="Active" description="Paused websites are not checked" checked={form.is_active} onChange={(v) => set("is_active", v)} />
        </div>
        <button type="submit" className="hidden" />
      </form>
    </Modal>
  );
}
