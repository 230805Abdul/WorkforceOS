import { afterEach, describe, expect, it, vi } from "vitest";
import { formatDay, initials, label, STATUS_LABELS, timeAgo, todayIso } from "./format";

describe("formatDay", () => {
  it("keeps the calendar day whatever the time zone", () => {
    // new Date("2026-03-01") would be UTC midnight, i.e. Feb 28 west of Greenwich.
    expect(formatDay("2026-03-01")).toBe(new Date(2026, 2, 1).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }));
  });
});

describe("initials", () => {
  it.each([
    ["Aisha Rahman", "AR"],
    ["sam super-admin", "SS"],
    ["Mary Jane Watson", "MJ"],
    ["  Cher  ", "C"],
  ])("%s -> %s", (name, expected) => expect(initials(name)).toBe(expected));
});

describe("label", () => {
  it("uses the map, and falls back to the raw key", () => {
    expect(label(STATUS_LABELS, "on_leave")).toBe("On leave");
    expect(label(STATUS_LABELS, "unknown_status")).toBe("unknown_status");
  });
});

describe("timeAgo", () => {
  afterEach(() => vi.useRealTimers());
  const ago = (ms) => new Date(Date.now() - ms).toISOString();

  it("describes recent times in words", () => {
    vi.useFakeTimers({ now: new Date("2026-12-20T12:00:00Z") });
    expect(timeAgo(ago(10 * 1000))).toBe("just now");
    expect(timeAgo(ago(5 * 60 * 1000))).toBe("5 min ago");
    expect(timeAgo(ago(3 * 3600 * 1000))).toBe("3 hr ago");
    expect(timeAgo(ago(24 * 3600 * 1000))).toBe("1 day ago");
    expect(timeAgo(ago(4 * 24 * 3600 * 1000))).toBe("4 days ago");
  });
});

describe("todayIso", () => {
  afterEach(() => vi.useRealTimers());
  it("pads month and day", () => {
    vi.useFakeTimers({ now: new Date(2026, 0, 5, 12) });
    expect(todayIso()).toBe("2026-01-05");
  });
});
