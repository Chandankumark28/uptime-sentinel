import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipProps,
} from "recharts";
import { fmtDateTime, fmtMs, fmtTick } from "../lib/format";
import type { LatencyByWebsite, MonitoringResult, TimePoint } from "../lib/types";
import { cx } from "./ui";

/** Categorical series slots, dark-surface steps of the validated reference palette (fixed order). */
export const SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"];
const SURFACE = "#0b0f19";
const AXIS = { stroke: "transparent", tickLine: false, tick: { fill: "#6b7590", fontSize: 11 } } as const;

type Fmt = (v: number, name: string) => string;

function ChartTooltip({ active, payload, label, valueFormat, labelFormat }: TooltipProps<number, string> & {
  valueFormat?: Fmt;
  labelFormat?: (l: string) => string;
}) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-ink-600 bg-ink-850/95 px-3 py-2 text-xs shadow-xl shadow-black/40 backdrop-blur">
      <div className="mb-1.5 font-medium text-fg">{labelFormat ? labelFormat(String(label)) : String(label)}</div>
      {payload.map((p) => (
        <div key={String(p.dataKey)} className="flex items-center justify-between gap-6 py-0.5">
          <span className="flex items-center gap-2 text-fg-muted">
            <span className="h-2 w-2 rounded-full" style={{ background: p.color }} />
            {p.name}
          </span>
          <span className="font-medium tabular-nums text-fg">
            {p.value === null || p.value === undefined ? "—" : valueFormat ? valueFormat(Number(p.value), String(p.name)) : p.value}
          </span>
        </div>
      ))}
    </div>
  );
}

function NoData({ height, text = "No monitoring data yet — checks run automatically every interval." }: { height: number; text?: string }) {
  return (
    <div style={{ height }} className="grid place-items-center rounded-lg border border-dashed border-ink-700 text-center text-sm text-fg-subtle">
      <span className="px-6">{text}</span>
    </div>
  );
}

export function UptimeChart({ points, bucketSeconds, height = 240 }: { points: TimePoint[]; bucketSeconds: number; height?: number }) {
  if (!points.length) return <NoData height={height} />;
  const min = Math.min(...points.map((p) => p.uptime_percent ?? 100));
  const floor = min >= 99 ? 95 : Math.max(0, Math.floor(min / 10) * 10);
  return (
    <ResponsiveContainer width="100%" height={height}>
      <AreaChart data={points} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
        <defs>
          <linearGradient id="uptimeFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={SERIES[0]} stopOpacity={0.35} />
            <stop offset="100%" stopColor={SERIES[0]} stopOpacity={0.02} />
          </linearGradient>
        </defs>
        <CartesianGrid vertical={false} strokeDasharray="0" />
        <XAxis dataKey="timestamp" {...AXIS} tickFormatter={(v) => fmtTick(v, bucketSeconds)} minTickGap={40} />
        <YAxis {...AXIS} domain={[floor, 100]} tickFormatter={(v) => `${v}%`} width={52} />
        <Tooltip
          cursor={{ stroke: "#3a4560", strokeWidth: 1 }}
          content={<ChartTooltip valueFormat={(v) => `${v.toFixed(2)}%`} labelFormat={fmtDateTime} />}
        />
        <Area type="monotone" dataKey="uptime_percent" name="Uptime" stroke={SERIES[0]} strokeWidth={2}
          fill="url(#uptimeFill)" dot={false} activeDot={{ r: 4, stroke: SURFACE, strokeWidth: 2 }} connectNulls isAnimationActive={false} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export function LatencyChart({ points, bucketSeconds, height = 240, warnMs }: {
  points: TimePoint[];
  bucketSeconds: number;
  height?: number;
  warnMs?: number;
}) {
  if (!points.length) return <NoData height={height} />;
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={points} margin={{ top: 8, right: 8, left: -8, bottom: 0 }}>
        <CartesianGrid vertical={false} />
        <XAxis dataKey="timestamp" {...AXIS} tickFormatter={(v) => fmtTick(v, bucketSeconds)} minTickGap={40} />
        <YAxis {...AXIS} tickFormatter={(v) => fmtMs(v)} width={60} />
        <Tooltip cursor={{ stroke: "#3a4560" }} content={<ChartTooltip valueFormat={(v) => fmtMs(v)} labelFormat={fmtDateTime} />} />
        <Legend verticalAlign="top" height={28} iconType="plainline" iconSize={14} />
        <Line type="monotone" dataKey="avg_latency_ms" name="Average" stroke={SERIES[0]} strokeWidth={2} dot={false}
          activeDot={{ r: 4, stroke: SURFACE, strokeWidth: 2 }} connectNulls isAnimationActive={false} />
        <Line type="monotone" dataKey="max_latency_ms" name="Peak" stroke={SERIES[1]} strokeWidth={2} strokeDasharray="4 3" dot={false}
          activeDot={{ r: 4, stroke: SURFACE, strokeWidth: 2 }} connectNulls isAnimationActive={false} />
        {warnMs !== undefined && (
          <Line dataKey={() => warnMs} name={`Warning (${fmtMs(warnMs)})`} stroke="#fbb315" strokeOpacity={0.5} strokeWidth={1}
            strokeDasharray="2 4" dot={false} activeDot={false} isAnimationActive={false} legendType="none" />
        )}
      </LineChart>
    </ResponsiveContainer>
  );
}

export function MultiLatencyChart({ data, height = 280 }: { data: LatencyByWebsite; height?: number }) {
  const names = data.websites.slice(0, 8);
  if (!data.points.length) return <NoData height={height} />;
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data.points} margin={{ top: 8, right: 8, left: -8, bottom: 0 }}>
        <CartesianGrid vertical={false} />
        <XAxis dataKey="timestamp" {...AXIS} tickFormatter={(v) => fmtTick(v, data.bucket_seconds)} minTickGap={40} />
        <YAxis {...AXIS} tickFormatter={(v) => fmtMs(v)} width={60} />
        <Tooltip cursor={{ stroke: "#3a4560" }} content={<ChartTooltip valueFormat={(v) => fmtMs(v)} labelFormat={fmtDateTime} />} />
        <Legend verticalAlign="top" height={44} iconType="plainline" iconSize={14} />
        {names.map((n, i) => (
          <Line key={n} type="monotone" dataKey={n} name={n} stroke={SERIES[i]} strokeWidth={2} dot={false}
            activeDot={{ r: 4, stroke: SURFACE, strokeWidth: 2 }} connectNulls isAnimationActive={false} />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}

export function IncidentBars({ data, height = 240 }: {
  data: Array<{ date: string; availability: number; ssl: number; latency: number }>;
  height?: number;
}) {
  if (!data.some((d) => d.availability + d.ssl + d.latency > 0)) {
    return <NoData height={height} text="No incidents in this period." />;
  }
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 8, right: 8, left: -20, bottom: 0 }} barCategoryGap="25%">
        <CartesianGrid vertical={false} />
        <XAxis dataKey="date" {...AXIS} tickFormatter={(v) => v.slice(5)} minTickGap={20} />
        <YAxis {...AXIS} allowDecimals={false} width={40} />
        <Tooltip cursor={{ fill: "rgba(255,255,255,0.03)" }} content={<ChartTooltip />} />
        <Legend verticalAlign="top" height={28} iconType="circle" iconSize={8} />
        <Bar dataKey="availability" name="Availability" stackId="a" fill={SERIES[0]} stroke={SURFACE} strokeWidth={2} />
        <Bar dataKey="ssl" name="SSL" stackId="a" fill={SERIES[1]} stroke={SURFACE} strokeWidth={2} />
        <Bar dataKey="latency" name="Latency" stackId="a" fill={SERIES[2]} stroke={SURFACE} strokeWidth={2} radius={[4, 4, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function DowntimeBars({ data, height = 240 }: { data: Array<{ date: string; downtime_minutes: number }>; height?: number }) {
  if (!data.some((d) => d.downtime_minutes > 0)) return <NoData height={height} text="No downtime recorded in this period." />;
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 8, right: 8, left: -12, bottom: 0 }} barCategoryGap="25%">
        <CartesianGrid vertical={false} />
        <XAxis dataKey="date" {...AXIS} tickFormatter={(v) => v.slice(5)} minTickGap={20} />
        <YAxis {...AXIS} width={48} tickFormatter={(v) => `${v}m`} />
        <Tooltip cursor={{ fill: "rgba(255,255,255,0.03)" }} content={<ChartTooltip valueFormat={(v) => `${v.toFixed(1)} min`} />} />
        <Bar dataKey="downtime_minutes" name="Downtime" fill={SERIES[7]} radius={[4, 4, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Heartbeat strip: one bar per recent check, oldest left. Status colour + tooltip text. */
export function Heartbeat({ results, slots = 40 }: { results: MonitoringResult[]; slots?: number }) {
  const recent = [...results].slice(0, slots).reverse();
  const empty = Math.max(0, slots - recent.length);
  const color = (r: MonitoringResult) =>
    !r.is_up ? "bg-crit" : r.severity === "WARNING" || r.severity === "CRITICAL" ? "bg-warn" : "bg-good";
  return (
    <div className="flex h-8 items-end gap-[3px]" aria-label="Recent check results">
      {Array.from({ length: empty }).map((_, i) => (
        <span key={`e${i}`} className="h-full flex-1 rounded-[3px] bg-ink-700/60" />
      ))}
      {recent.map((r) => (
        <span
          key={r.id}
          title={`${fmtDateTime(r.checked_at)} — ${r.is_up ? "UP" : "DOWN"}${r.status_code ? ` HTTP ${r.status_code}` : ""}${r.latency_ms != null ? ` · ${fmtMs(r.latency_ms)}` : ""}${r.error_message ? ` · ${r.error_message}` : ""}`}
          className={cx("h-full flex-1 rounded-[3px] transition hover:opacity-80", color(r))}
        />
      ))}
    </div>
  );
}

export function UsageBar({ value, label }: { value: number | null | undefined; label: string }) {
  const v = value ?? 0;
  const tone = v >= 90 ? "bg-crit" : v >= 75 ? "bg-warn" : "bg-info";
  return (
    <div>
      <div className="mb-1 flex justify-between text-xs">
        <span className="text-fg-muted">{label}</span>
        <span className="tabular-nums text-fg">{value == null ? "—" : `${v.toFixed(1)}%`}</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-ink-700">
        <div className={cx("h-full rounded-full transition-all", tone)} style={{ width: `${Math.min(100, v)}%` }} />
      </div>
    </div>
  );
}
