import { useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import {
  Activity,
  BarChart3,
  BellRing,
  BookOpen,
  Globe,
  LayoutDashboard,
  Menu,
  ScrollText,
  Server,
  Settings,
  ShieldCheck,
  Siren,
  X,
  type LucideIcon,
} from "lucide-react";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { timeAgo } from "../lib/format";
import { cx } from "./ui";

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  badge?: "incidents" | "alerts";
}

const NAV: Array<{ section: string; items: NavItem[] }> = [
  {
    section: "Monitor",
    items: [
      { to: "/", label: "Overview", icon: LayoutDashboard },
      { to: "/websites", label: "Websites", icon: Globe },
      { to: "/ssl", label: "SSL Certificates", icon: ShieldCheck },
    ],
  },
  {
    section: "Respond",
    items: [
      { to: "/incidents", label: "Incidents", icon: Siren, badge: "incidents" },
      { to: "/alerts", label: "Alerts", icon: BellRing, badge: "alerts" },
      { to: "/logs", label: "Logs", icon: ScrollText },
    ],
  },
  {
    section: "Insights",
    items: [
      { to: "/analytics", label: "Analytics", icon: BarChart3 },
      { to: "/infrastructure", label: "Infrastructure", icon: Server },
      { to: "/settings", label: "Settings", icon: Settings },
    ],
  },
];

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const overview = useApi(() => api.overview(), [], 15000);
  const alertSummary = useApi(() => api.alertSummary(), [], 15000);
  const health = useApi(() => api.health(), [], 10000);
  const counts = {
    incidents: overview.data?.active_incidents ?? 0,
    alerts: alertSummary.data?.total_unacknowledged ?? 0,
  };
  const running = health.data?.scheduler.running;
  const healthy = !health.error && health.data?.status === "ok";

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2.5 px-5 py-5">
        <div className="grid h-9 w-9 place-items-center rounded-xl bg-gradient-to-br from-brand-500 to-accent-400 shadow-lg shadow-brand-500/30">
          <Activity size={19} className="text-white" strokeWidth={2.5} />
        </div>
        <div>
          <div className="text-[15px] font-semibold tracking-tight">UptimeSentinel</div>
          <div className="text-[11px] text-fg-subtle">Uptime · SSL · Incidents</div>
        </div>
      </div>

      <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-2" aria-label="Main navigation">
        {NAV.map((group) => (
          <div key={group.section}>
            <div className="px-3 pb-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-fg-subtle">{group.section}</div>
            <div className="space-y-0.5">
              {group.items.map((item) => {
                const count = item.badge ? counts[item.badge] : 0;
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.to === "/"}
                    onClick={onNavigate}
                    className={({ isActive }) =>
                      cx(
                        "group flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition",
                        isActive
                          ? "bg-gradient-to-r from-brand-500/20 to-brand-500/5 text-fg shadow-[inset_2px_0_0_var(--color-brand-400)]"
                          : "text-fg-muted hover:bg-ink-800 hover:text-fg",
                      )
                    }
                  >
                    <item.icon size={17} className="shrink-0" />
                    <span className="flex-1">{item.label}</span>
                    {count > 0 && (
                      <span className={cx(
                        "rounded-full px-1.5 py-px text-[10px] font-semibold tabular-nums",
                        item.badge === "incidents" ? "bg-crit/20 text-[#f26b6c]" : "bg-warn/15 text-warn",
                      )}>
                        {count}
                      </span>
                    )}
                  </NavLink>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      <div className="m-3 rounded-xl border border-ink-700 bg-ink-850 p-3 text-xs">
        <div className="flex items-center gap-2">
          <span className={cx("pulse-dot h-2 w-2 rounded-full", healthy ? "bg-good text-good" : "bg-crit text-crit")} />
          <span className="font-medium text-fg">{healthy ? "All systems operational" : health.error ? "API unreachable" : "Checking…"}</span>
        </div>
        <div className="mt-1.5 text-fg-subtle">
          Scheduler {running ? "running" : "stopped"}
          {health.data?.scheduler.last_tick_at && ` · tick ${timeAgo(health.data.scheduler.last_tick_at)}`}
        </div>
        <div className="mt-0.5 text-fg-subtle">DB: {health.data?.database.dialect ?? "—"}</div>
        <a href="/docs" target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1.5 text-brand-400 hover:underline">
          <BookOpen size={12} /> API docs (Swagger)
        </a>
      </div>
    </div>
  );
}

export function Layout({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  return (
    <div className="app-backdrop flex min-h-full">
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 border-r border-ink-800 bg-ink-900/70 backdrop-blur lg:block">
        <Sidebar />
      </aside>

      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/60" onClick={() => setOpen(false)} />
          <aside className="relative h-full w-72 border-r border-ink-700 bg-ink-900">
            <button className="absolute right-3 top-5 text-fg-muted" onClick={() => setOpen(false)} aria-label="Close menu">
              <X size={20} />
            </button>
            <Sidebar onNavigate={() => setOpen(false)} />
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center gap-3 border-b border-ink-800 bg-ink-950/80 px-4 py-3 backdrop-blur lg:hidden">
          <button onClick={() => setOpen(true)} aria-label="Open menu" className="rounded-lg p-1.5 text-fg-muted hover:bg-ink-800">
            <Menu size={20} />
          </button>
          <span className="font-semibold">UptimeSentinel</span>
        </header>
        <main key={location.pathname} className="mx-auto w-full max-w-[1500px] flex-1 px-4 py-6 sm:px-6 lg:px-8">
          {children}
        </main>
      </div>
    </div>
  );
}
