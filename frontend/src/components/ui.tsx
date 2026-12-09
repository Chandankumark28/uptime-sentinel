import { useEffect, type ButtonHTMLAttributes, type ReactNode } from "react";
import {
  AlertOctagon,
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  CircleDashed,
  CircleHelp,
  Info,
  Loader2,
  PauseCircle,
  X,
  XCircle,
  type LucideIcon,
} from "lucide-react";
import type { IncidentSeverity, IncidentStatus, Severity, WebsiteStatus } from "../lib/types";

export function cx(...classes: Array<string | false | null | undefined>): string {
  return classes.filter(Boolean).join(" ");
}

/* ------------------------------------------------------------------ layout */
export function PageHeader({ title, subtitle, icon: Icon, actions }: {
  title: string;
  subtitle?: string;
  icon?: LucideIcon;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="flex items-center gap-3">
        {Icon && (
          <div className="grid h-10 w-10 place-items-center rounded-xl border border-ink-600 bg-ink-800 text-brand-400">
            <Icon size={20} />
          </div>
        )}
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-fg">{title}</h1>
          {subtitle && <p className="mt-0.5 text-sm text-fg-muted">{subtitle}</p>}
        </div>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Card({ title, subtitle, actions, children, className, bodyClassName }: {
  title?: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
}) {
  return (
    <section className={cx("card", className)}>
      {(title || actions) && (
        <header className="flex items-start justify-between gap-3 border-b border-ink-700/70 px-5 py-3.5">
          <div>
            {title && <h2 className="text-sm font-semibold text-fg">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs text-fg-subtle">{subtitle}</p>}
          </div>
          {actions && <div className="flex items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={cx("p-5", bodyClassName)}>{children}</div>
    </section>
  );
}

const ACCENTS = {
  brand: "from-brand-500/20 text-brand-400",
  good: "from-good/20 text-good",
  warn: "from-warn/20 text-warn",
  crit: "from-crit/20 text-crit",
  info: "from-info/20 text-info",
  cyan: "from-accent-400/20 text-accent-400",
} as const;

export function StatCard({ label, value, hint, icon: Icon, accent = "brand", onClick }: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  icon: LucideIcon;
  accent?: keyof typeof ACCENTS;
  onClick?: () => void;
}) {
  const Comp = onClick ? "button" : "div";
  return (
    <Comp
      onClick={onClick}
      className={cx(
        "card group relative overflow-hidden p-4 text-left transition",
        onClick && "cursor-pointer hover:border-ink-500 hover:-translate-y-0.5",
      )}
    >
      <div className={cx("pointer-events-none absolute -right-6 -top-6 h-24 w-24 rounded-full bg-gradient-to-br to-transparent blur-xl", ACCENTS[accent])} />
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium uppercase tracking-wider text-fg-subtle">{label}</span>
        <span className={cx("grid h-8 w-8 place-items-center rounded-lg bg-ink-800", ACCENTS[accent].split(" ")[1])}>
          <Icon size={16} />
        </span>
      </div>
      <div className="mt-3 text-2xl font-semibold tracking-tight text-fg tabular-nums">{value}</div>
      {hint && <div className="mt-1 text-xs text-fg-muted">{hint}</div>}
    </Comp>
  );
}

/* ------------------------------------------------------------------ badges */
type Tone = "good" | "warn" | "serious" | "crit" | "info" | "muted" | "brand";
const TONE: Record<Tone, string> = {
  good: "bg-good/12 text-[#3fd45a] ring-good/30",
  warn: "bg-warn/12 text-warn ring-warn/30",
  serious: "bg-serious/12 text-serious ring-serious/30",
  crit: "bg-crit/15 text-[#f26b6c] ring-crit/35",
  info: "bg-info/12 text-[#6aabf1] ring-info/30",
  muted: "bg-ink-700/60 text-fg-muted ring-ink-500/40",
  brand: "bg-brand-500/12 text-brand-400 ring-brand-500/30",
};

export function Badge({ tone = "muted", icon: Icon, children, pulse }: {
  tone?: Tone;
  icon?: LucideIcon;
  children: ReactNode;
  pulse?: boolean;
}) {
  return (
    <span className={cx("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset", TONE[tone])}>
      {pulse ? <span className="pulse-dot h-1.5 w-1.5 rounded-full bg-current" /> : Icon ? <Icon size={12} /> : null}
      {children}
    </span>
  );
}

const WEBSITE_STATUS: Record<WebsiteStatus, { tone: Tone; icon: LucideIcon; label: string }> = {
  UP: { tone: "good", icon: CheckCircle2, label: "Up" },
  DOWN: { tone: "crit", icon: XCircle, label: "Down" },
  DEGRADED: { tone: "warn", icon: AlertTriangle, label: "Degraded" },
  PENDING: { tone: "muted", icon: CircleDashed, label: "Pending" },
  PAUSED: { tone: "muted", icon: PauseCircle, label: "Paused" },
  UNKNOWN: { tone: "muted", icon: CircleHelp, label: "Unknown" },
};

export function StatusBadge({ status }: { status: WebsiteStatus }) {
  const s = WEBSITE_STATUS[status] ?? WEBSITE_STATUS.UNKNOWN;
  return (
    <Badge tone={s.tone} icon={s.icon} pulse={status === "DOWN"}>
      {s.label}
    </Badge>
  );
}

const SEVERITY: Record<string, { tone: Tone; icon: LucideIcon }> = {
  OK: { tone: "good", icon: CheckCircle2 },
  INFO: { tone: "info", icon: Info },
  WARNING: { tone: "warn", icon: AlertTriangle },
  CRITICAL: { tone: "crit", icon: AlertOctagon },
  UNKNOWN: { tone: "muted", icon: CircleHelp },
};

export function SeverityBadge({ severity }: { severity: Severity | string | null | undefined }) {
  const key = (severity ?? "UNKNOWN").toUpperCase();
  const s = SEVERITY[key] ?? SEVERITY.UNKNOWN;
  return (
    <Badge tone={s.tone} icon={s.icon}>
      {key}
    </Badge>
  );
}

const INC_SEVERITY: Record<IncidentSeverity, Tone> = { critical: "crit", high: "serious", medium: "warn", low: "info" };
export function IncidentSeverityBadge({ severity }: { severity: IncidentSeverity }) {
  return (
    <Badge tone={INC_SEVERITY[severity] ?? "muted"} icon={severity === "critical" ? AlertOctagon : AlertTriangle}>
      {severity.charAt(0).toUpperCase() + severity.slice(1)}
    </Badge>
  );
}

const INC_STATUS: Record<IncidentStatus, { tone: Tone; icon: LucideIcon }> = {
  open: { tone: "crit", icon: AlertOctagon },
  investigating: { tone: "warn", icon: Loader2 },
  resolved: { tone: "good", icon: CheckCircle2 },
  closed: { tone: "muted", icon: CheckCircle2 },
};
export function IncidentStatusBadge({ status }: { status: IncidentStatus }) {
  const s = INC_STATUS[status];
  return (
    <Badge tone={s.tone} icon={s.icon} pulse={status === "open"}>
      {status.charAt(0).toUpperCase() + status.slice(1)}
    </Badge>
  );
}

/* ------------------------------------------------------------------ controls */
type Variant = "primary" | "secondary" | "ghost" | "danger";
const VARIANTS: Record<Variant, string> = {
  primary: "bg-gradient-to-b from-brand-500 to-brand-600 text-white shadow-[0_1px_0_rgba(255,255,255,0.15)_inset,0_6px_20px_-8px_rgba(99,102,241,0.7)] hover:brightness-110",
  secondary: "border border-ink-600 bg-ink-800 text-fg hover:border-ink-500 hover:bg-ink-700",
  ghost: "text-fg-muted hover:bg-ink-800 hover:text-fg",
  danger: "border border-crit/40 bg-crit/10 text-[#f26b6c] hover:bg-crit/20",
};

export function Button({ variant = "secondary", icon: Icon, loading, size = "md", className, children, disabled, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; icon?: LucideIcon; loading?: boolean; size?: "sm" | "md" }) {
  return (
    <button
      {...rest}
      disabled={disabled || loading}
      className={cx(
        "inline-flex items-center justify-center gap-2 rounded-lg font-medium transition disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" ? "px-2.5 py-1.5 text-xs" : "px-3.5 py-2 text-sm",
        VARIANTS[variant],
        className,
      )}
    >
      {loading ? <Loader2 size={size === "sm" ? 13 : 15} className="animate-spin" /> : Icon ? <Icon size={size === "sm" ? 13 : 15} /> : null}
      {children}
    </button>
  );
}

export function Segmented<T extends string | number>({ value, options, onChange, ariaLabel }: {
  value: T;
  options: Array<{ value: T; label: string }>;
  onChange: (v: T) => void;
  ariaLabel?: string;
}) {
  return (
    <div role="group" aria-label={ariaLabel} className="inline-flex rounded-lg border border-ink-600 bg-ink-850 p-0.5">
      {options.map((o) => (
        <button
          key={String(o.value)}
          onClick={() => onChange(o.value)}
          aria-pressed={o.value === value}
          className={cx(
            "rounded-md px-2.5 py-1 text-xs font-medium transition",
            o.value === value ? "bg-ink-600 text-fg shadow" : "text-fg-muted hover:text-fg",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Toggle({ checked, onChange, label, description }: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: string;
  description?: string;
}) {
  return (
    <label className="flex cursor-pointer items-start justify-between gap-4 py-1">
      <span>
        <span className="block text-sm text-fg">{label}</span>
        {description && <span className="mt-0.5 block text-xs text-fg-subtle">{description}</span>}
      </span>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        onClick={() => onChange(!checked)}
        className={cx("relative mt-0.5 h-5 w-9 shrink-0 rounded-full transition", checked ? "bg-brand-500" : "bg-ink-600")}
      >
        <span className={cx("absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition", checked ? "left-[18px]" : "left-0.5")} />
      </button>
    </label>
  );
}

export function Field({ label, hint, children, error }: { label: string; hint?: string; children: ReactNode; error?: string }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-xs font-medium text-fg-muted">{label}</span>
      {children}
      {hint && !error && <span className="mt-1 block text-xs text-fg-subtle">{hint}</span>}
      {error && <span className="mt-1 block text-xs text-[#f26b6c]">{error}</span>}
    </label>
  );
}

/* ------------------------------------------------------------------ feedback */
export function Spinner({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-10 text-sm text-fg-muted">
      <Loader2 size={16} className="animate-spin" /> {label}
    </div>
  );
}

export function ErrorBanner({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex items-center justify-between gap-3 rounded-xl border border-crit/40 bg-crit/10 px-4 py-3 text-sm text-[#f7a1a1]">
      <span className="flex items-center gap-2"><XCircle size={16} /> {message}</span>
      {onRetry && <Button size="sm" variant="ghost" onClick={onRetry}>Retry</Button>}
    </div>
  );
}

export function EmptyState({ icon: Icon, title, description, action }: {
  icon: LucideIcon;
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-12 text-center">
      <div className="mb-3 grid h-12 w-12 place-items-center rounded-2xl border border-ink-600 bg-ink-800 text-fg-subtle">
        <Icon size={22} />
      </div>
      <p className="text-sm font-medium text-fg">{title}</p>
      {description && <p className="mt-1 max-w-sm text-sm text-fg-subtle">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Pagination({ total, limit, offset, onChange }: {
  total: number;
  limit: number;
  offset: number;
  onChange: (offset: number) => void;
}) {
  if (total <= limit) return <div className="px-1 pt-3 text-xs text-fg-subtle">{total} result{total === 1 ? "" : "s"}</div>;
  const page = Math.floor(offset / limit) + 1;
  const pages = Math.ceil(total / limit);
  return (
    <div className="flex items-center justify-between px-1 pt-3 text-xs text-fg-subtle">
      <span>
        {offset + 1}–{Math.min(offset + limit, total)} of {total}
      </span>
      <div className="flex items-center gap-1">
        <Button size="sm" variant="ghost" icon={ChevronLeft} disabled={page <= 1} onClick={() => onChange(Math.max(0, offset - limit))} aria-label="Previous page">
          Prev
        </Button>
        <span className="px-2">Page {page} / {pages}</span>
        <Button size="sm" variant="ghost" disabled={page >= pages} onClick={() => onChange(offset + limit)} aria-label="Next page">
          Next <ChevronRight size={13} />
        </Button>
      </div>
    </div>
  );
}

export function Modal({ open, title, onClose, children, footer, wide }: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/60 p-4 pt-[8vh] backdrop-blur-sm" onMouseDown={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onMouseDown={(e) => e.stopPropagation()}
        className={cx("card fade-in w-full shadow-2xl shadow-black/50", wide ? "max-w-3xl" : "max-w-lg")}
      >
        <div className="flex items-center justify-between border-b border-ink-700 px-5 py-4">
          <h3 className="text-base font-semibold">{title}</h3>
          <button onClick={onClose} className="rounded-md p-1 text-fg-subtle hover:bg-ink-800 hover:text-fg" aria-label="Close dialog">
            <X size={18} />
          </button>
        </div>
        <div className="max-h-[70vh] overflow-y-auto px-5 py-4">{children}</div>
        {footer && <div className="flex justify-end gap-2 border-t border-ink-700 px-5 py-3">{footer}</div>}
      </div>
    </div>
  );
}

export function ConfirmDialog({ open, title, message, confirmLabel = "Confirm", danger, loading, onConfirm, onClose }: {
  open: boolean;
  title: string;
  message: ReactNode;
  confirmLabel?: string;
  danger?: boolean;
  loading?: boolean;
  onConfirm: () => void;
  onClose: () => void;
}) {
  return (
    <Modal
      open={open}
      title={title}
      onClose={onClose}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant={danger ? "danger" : "primary"} loading={loading} onClick={onConfirm}>{confirmLabel}</Button>
        </>
      }
    >
      <div className="text-sm text-fg-muted">{message}</div>
    </Modal>
  );
}

/* ------------------------------------------------------------------ table */
export function Table({ children }: { children: ReactNode }) {
  return (
    <div className="-mx-5 overflow-x-auto">
      <table className="w-full min-w-[640px] text-left text-sm">{children}</table>
    </div>
  );
}
export const th = "px-5 py-2.5 text-[11px] font-semibold uppercase tracking-wider text-fg-subtle border-b border-ink-700";
export const td = "px-5 py-3 border-b border-ink-800 align-middle";
