import { describe, expect, it } from "vitest";
import { fromLocalInput, isUrl, toLocalInput } from "./format";

describe("interview time helpers", () => {
  it("round-trips a local date-time through the API's ISO form", () => {
    const iso = fromLocalInput("2027-03-02T14:30");
    expect(iso).toMatch(/Z$/);
    expect(toLocalInput(iso)).toBe("2027-03-02T14:30");
  });

  it("leaves unparseable input for the server to reject", () => {
    expect(fromLocalInput("")).toBe("");
  });

  it("recognises meeting links", () => {
    expect(isUrl("https://meet.example.com/x")).toBe(true);
    expect(isUrl("Room 4")).toBe(false);
  });
});
