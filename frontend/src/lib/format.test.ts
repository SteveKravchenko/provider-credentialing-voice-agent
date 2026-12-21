import { describe, expect, it } from "vitest";

import { clock, daysLabel, formatDate, formatDuration, humanize, percent, relativeTime } from "./format";

describe("format", () => {
  it("formats durations at each scale", () => {
    expect(formatDuration(null)).toBe("—");
    expect(formatDuration(420)).toBe("420 ms");
    expect(formatDuration(42_000)).toBe("42s");
    expect(formatDuration(18 * 60_000 + 5_000)).toBe("18m 5s");
    expect(formatDuration(2 * 3_600_000 + 15 * 60_000)).toBe("2h 15m");
  });

  it("treats plain dates as calendar days", () => {
    expect(formatDate("2026-03-01")).toBe("Mar 1, 2026");
    expect(formatDate(null)).toBe("—");
  });

  it("describes expiry and relative time", () => {
    expect(daysLabel(-3)).toBe("Expired 3 d ago");
    expect(daysLabel(0)).toBe("Expires today");
    expect(daysLabel(45)).toBe("45 days left");
    expect(daysLabel(null)).toBe("No expiry");
    const now = Date.parse("2026-12-21T12:00:00Z");
    expect(relativeTime("2026-12-21T11:59:50Z", now)).toBe("just now");
    expect(relativeTime("2026-12-21T09:00:00Z", now)).toBe("3 h ago");
    expect(relativeTime("2026-12-20T09:00:00Z", now)).toBe("yesterday");
  });

  it("humanizes enum values", () => {
    expect(humanize("pending_info")).toBe("Pending info");
    expect(percent(0.874)).toBe("87%");
    expect(clock(125_000)).toBe("2:05");
  });
});
