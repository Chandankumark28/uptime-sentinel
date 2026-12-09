import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { IncidentStatusBadge, SeverityBadge, StatusBadge } from "../components/ui";
import { Heartbeat } from "../components/charts";
import type { MonitoringResult } from "../lib/types";

describe("status indicators", () => {
  it("renders website status labels (never colour alone)", () => {
    render(<><StatusBadge status="UP" /><StatusBadge status="DOWN" /><StatusBadge status="DEGRADED" /></>);
    expect(screen.getByText("Up")).toBeInTheDocument();
    expect(screen.getByText("Down")).toBeInTheDocument();
    expect(screen.getByText("Degraded")).toBeInTheDocument();
  });
  it("renders severities and incident status", () => {
    render(<><SeverityBadge severity="CRITICAL" /><SeverityBadge severity={null} /><IncidentStatusBadge status="investigating" /></>);
    expect(screen.getByText("CRITICAL")).toBeInTheDocument();
    expect(screen.getByText("UNKNOWN")).toBeInTheDocument();
    expect(screen.getByText("Investigating")).toBeInTheDocument();
  });
  it("heartbeat renders one bar per slot with check details", () => {
    const r = (id: number, is_up: boolean): MonitoringResult => ({
      id, website_id: 1, checked_at: new Date().toISOString(), is_up, status_code: is_up ? 200 : 500, latency_ms: 50,
      error_type: null, error_message: is_up ? null : "HTTP 500", severity: is_up ? "OK" : "CRITICAL", ssl_days_remaining: null, source: "scheduler",
    });
    const { container } = render(<Heartbeat results={[r(2, false), r(1, true)]} slots={10} />);
    const bars = container.querySelectorAll("[aria-label='Recent check results'] > span");
    expect(bars).toHaveLength(10);
    expect(container.querySelector("[title*='HTTP 500']")).not.toBeNull();
  });
});
