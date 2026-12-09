import { describe, expect, it } from "vitest";
import { fmtDuration, fmtMs, fmtPercent, hostOf, timeAgo } from "../lib/format";
import { qs } from "../lib/api";

describe("formatters", () => {
  it("formats latency", () => {
    expect(fmtMs(null)).toBe("—");
    expect(fmtMs(12.6)).toBe("13 ms");
    expect(fmtMs(2530)).toBe("2.53 s");
  });
  it("formats percentages", () => {
    expect(fmtPercent(100)).toBe("100%");
    expect(fmtPercent(99.456, 2)).toBe("99.46%");
    expect(fmtPercent(undefined)).toBe("—");
  });
  it("formats durations", () => {
    expect(fmtDuration(42)).toBe("42s");
    expect(fmtDuration(125)).toBe("2m 5s");
    expect(fmtDuration(3 * 3600 + 120)).toBe("3h 2m");
    expect(fmtDuration(26 * 3600)).toBe("1d 2h");
  });
  it("formats relative time", () => {
    const now = Date.parse("2026-01-01T12:00:00Z");
    expect(timeAgo(null)).toBe("never");
    expect(timeAgo("2026-01-01T11:59:58Z", now)).toBe("just now");
    expect(timeAgo("2026-01-01T11:55:00Z", now)).toBe("5m ago");
    expect(timeAgo("2026-01-01T09:00:00Z", now)).toBe("3h ago");
  });
  it("extracts host and builds query strings", () => {
    expect(hostOf("https://shop.example.com/x")).toBe("shop.example.com");
    expect(hostOf("not a url")).toBe("not a url");
    expect(qs({ a: 1, b: "", c: undefined, d: false })).toBe("?a=1&d=false");
    expect(qs({})).toBe("");
  });
});
