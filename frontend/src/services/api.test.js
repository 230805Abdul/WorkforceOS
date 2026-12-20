import { beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, configureAuth } from "./api";

/** Replace fetch with a queue of canned responses ({ status, body } or { reject: error }); returns the mock so tests can inspect the requests. */
function mockFetch(...responses) {
  const fn = vi.fn();
  for (const r of responses) {
    if (r.reject) fn.mockRejectedValueOnce(r.reject);
    else fn.mockResolvedValueOnce(new Response(r.body === undefined ? null : JSON.stringify(r.body), { status: r.status ?? 200 }));
  }
  vi.stubGlobal("fetch", fn);
  return fn;
}

beforeEach(() => {
  vi.unstubAllGlobals();
  configureAuth({ token: null, unauthorized: () => {}, reauth: null });
});

describe("requests", () => {
  it("drops empty query parameters and keeps the rest", async () => {
    const fetch = mockFetch({ body: { items: [], total: 0, page: 2, page_size: 10 } });
    await api.employees.list({ search: "", employment_status: undefined, department_id: null, sort: "name", page: 2, page_size: 10 });
    expect(fetch.mock.calls[0][0]).toBe("/api/employees?sort=name&page=2&page_size=10");
  });

  it("sends the CSRF token on changes, never on reads", async () => {
    configureAuth({ token: "csrf-123" });
    const fetch = mockFetch({ body: [] }, { status: 201, body: { id: "DEP-4001" } });
    await api.departments.list();
    await api.departments.create({ name: "Legal", code: "LEG" });
    const [, read] = fetch.mock.calls[0];
    const [, write] = fetch.mock.calls[1];
    expect(read.headers["X-CSRF-Token"]).toBeUndefined();
    expect(write.headers).toMatchObject({ "X-CSRF-Token": "csrf-123", "Content-Type": "application/json" });
    expect(write.method).toBe("POST");
    expect(JSON.parse(write.body)).toEqual({ name: "Legal", code: "LEG" });
    expect(write.credentials).toBe("include");
  });

  it("returns null for 204 No Content", async () => {
    mockFetch({ status: 204 });
    await expect(api.jobs.remove("JOB-1001")).resolves.toBeNull();
  });
});

describe("errors", () => {
  it("turns an error response into an ApiError with the field errors and code", async () => {
    mockFetch({ status: 422, body: { detail: "Please fix the highlighted fields.", errors: { name: "Required" }, code: "invalid" } });
    const error = await api.departments.create({}).catch((e) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ message: "Please fix the highlighted fields.", status: 422, errors: { name: "Required" }, code: "invalid" });
  });

  it("explains a backend that can't be reached", async () => {
    mockFetch({ reject: new TypeError("Failed to fetch") });
    await expect(api.health()).rejects.toThrow(/Cannot reach the WorkforceOS API/);
  });

  it("treats an empty 502 from the dev proxy as an unreachable backend", async () => {
    mockFetch({ status: 502 });
    await expect(api.health()).rejects.toThrow(/Cannot reach the WorkforceOS API/);
  });

  it("passes an aborted request through untouched", async () => {
    mockFetch({ reject: new DOMException("aborted", "AbortError") });
    await expect(api.health()).rejects.toMatchObject({ name: "AbortError" });
  });
});

describe("session handling", () => {
  it("reports a 401 as 'signed out'", async () => {
    const unauthorized = vi.fn();
    configureAuth({ unauthorized });
    mockFetch({ status: 401, body: { detail: "Session expired", code: "session_expired" } });
    await expect(api.employees.list()).rejects.toMatchObject({ status: 401 });
    expect(unauthorized).toHaveBeenCalledWith(expect.objectContaining({ code: "session_expired" }));
  });

  it("does not treat a 401 from the sign-in check as a lost session", async () => {
    const unauthorized = vi.fn();
    configureAuth({ unauthorized });
    mockFetch({ status: 401, body: { detail: "Not signed in" } });
    await expect(api.auth.me()).rejects.toMatchObject({ status: 401 });
    expect(unauthorized).not.toHaveBeenCalled();
  });

  it("asks for the password once, then repeats the same request", async () => {
    const reauth = vi.fn().mockResolvedValue(true);
    configureAuth({ reauth });
    const fetch = mockFetch({ status: 403, body: { detail: "Confirm your password", code: "reauth_required" } },
      { body: { ok: true } });
    await expect(api.users.revokeSessions("USR-1")).resolves.toEqual({ ok: true });
    expect(reauth).toHaveBeenCalledTimes(1);
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(fetch.mock.calls[1][0]).toBe(fetch.mock.calls[0][0]);
  });

  it("gives up when the password prompt is cancelled", async () => {
    configureAuth({ reauth: vi.fn().mockResolvedValue(false) });
    const fetch = mockFetch({ status: 403, body: { detail: "Confirm your password", code: "reauth_required" } });
    await expect(api.users.revokeSessions("USR-1")).rejects.toMatchObject({ code: "reauth_cancelled" });
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});
