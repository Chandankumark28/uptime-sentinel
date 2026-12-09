import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import App from "../App";
import { ToastProvider } from "../components/toast";
import { installMockApi } from "./mockApi";

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ToastProvider><App /></ToastProvider>
    </MemoryRouter>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("Overview dashboard", () => {
  it("shows KPIs and website status from the API", async () => {
    installMockApi();
    renderAt("/");
    expect(await screen.findByText("97.25%")).toBeInTheDocument();
    expect(screen.getByText("210 ms")).toBeInTheDocument();
    expect(await screen.findByText("Example")).toBeInTheDocument();
    expect(screen.getByText("All systems operational")).toBeInTheDocument();
    // empty monitoring history renders an explanatory state, not a broken chart
    expect(screen.getAllByText(/No monitoring data yet/).length).toBeGreaterThan(0);
  });

  it("shows an error banner when the API is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("network"); }));
    renderAt("/");
    expect((await screen.findAllByText(/Cannot reach the UptimeSentinel API/)).length).toBeGreaterThan(0);
  });
});

describe("navigation", () => {
  it("every sidebar link routes to a real page", async () => {
    installMockApi({
      "GET /api/ssl/certificates": [],
      "GET /api/alerts": { total: 0, limit: 25, offset: 0, items: [] },
      "GET /api/alerts/conditions": { availability: [], latency: [], ssl: [], deduplication: "dedupe", recovery_notifications: true },
      "GET /api/logs/events": [],
      "GET /api/analytics/latency-by-website": { bucket_seconds: 3600, websites: [], points: [] },
      "GET /api/analytics/incidents": { days: 7, daily: [], by_severity: {}, by_status: {}, mttr_seconds: null, total_downtime_minutes: 0 },
      "GET /api/analytics/report": [],
      "GET /api/infrastructure/hosts": [],
      "GET /api/probes/summary": [],
      "GET /api/integrations/archives": [],
      "GET /api/integrations": {},
    });
    const user = userEvent.setup();
    renderAt("/");
    const nav = screen.getByRole("navigation", { name: "Main navigation" });
    const pages: Array<[string, string]> = [
      ["Websites", "Website Monitoring"], ["SSL Certificates", "SSL Certificates"], ["Incidents", "Incidents"],
      ["Alerts", "Alerts"], ["Logs", "Logs"], ["Analytics", "Analytics"], ["Infrastructure", "Infrastructure"],
      ["Settings", "Settings"], ["Overview", "Overview"],
    ];
    for (const [link, heading] of pages) {
      await user.click(within(nav).getByText(link));
      expect(await screen.findByRole("heading", { level: 1, name: heading })).toBeInTheDocument();
    }
  });
});

describe("website management", () => {
  it("validates and submits the add-website form", async () => {
    const { calls } = installMockApi();
    const user = userEvent.setup();
    renderAt("/websites");
    await screen.findByText("Example");
    await user.click(screen.getAllByRole("button", { name: /Add website/ })[0]);
    const dialog = await screen.findByRole("dialog", { name: "Add website" });

    await user.click(within(dialog).getByRole("button", { name: "Start monitoring" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("Name is required");

    await user.type(within(dialog).getByPlaceholderText("Marketing site"), "New site");
    const url = within(dialog).getByPlaceholderText("https://example.com/health");
    await user.clear(url);
    await user.type(url, "ftp://bad");
    await user.click(within(dialog).getByRole("button", { name: "Start monitoring" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("http:// or https://");

    await user.clear(url);
    await user.type(url, "https://new.test");
    await user.click(within(dialog).getByRole("button", { name: "Start monitoring" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/api/websites")).toBe(true));
    const post = calls.find((c) => c.method === "POST")!;
    expect(post.body).toMatchObject({ name: "New site", url: "https://new.test", check_ssl: true });
    expect(await screen.findByText("Now monitoring New site")).toBeInTheDocument();
  });

  it("surfaces backend validation errors (e.g. duplicate URL)", async () => {
    installMockApi({
      "POST /api/websites": new Response(JSON.stringify({ detail: "A website with URL https://example.test already exists" }), { status: 409 }),
    });
    const user = userEvent.setup();
    renderAt("/websites?new=1");
    const dialog = await screen.findByRole("dialog", { name: "Add website" });
    await user.type(within(dialog).getByPlaceholderText("Marketing site"), "Dup");
    const url = within(dialog).getByPlaceholderText("https://example.com/health");
    await user.clear(url);
    await user.type(url, "https://example.test");
    await user.click(within(dialog).getByRole("button", { name: "Start monitoring" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("already exists");
  });
});
