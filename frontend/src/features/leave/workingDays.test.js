import { describe, expect, it } from "vitest";
import { workingDays } from "./workingDays";

describe("workingDays", () => {
  it.each([
    ["2027-03-01", "2027-03-05", 5],
    ["2027-03-01", "2027-03-01", 1],
    ["2027-03-06", "2027-03-07", 0],
    ["2027-03-05", "2027-03-08", 2],
    ["2027-03-01", "2027-03-14", 10],
    ["2027-03-03", "2027-03-02", 0],
    ["", "2027-03-02", 0],
  ])("%s to %s is %i working days", (start, end, expected) => {
    expect(workingDays(start, end)).toBe(expected);
  });
});
