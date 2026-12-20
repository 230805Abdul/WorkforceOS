import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { usePagedFetch } from "./usePagedFetch";

/** A fake list endpoint over `count` rows. */
function endpoint(count) {
  const state = { count };
  const fn = vi.fn(async ({ page, page_size }) => {
    const ids = Array.from({ length: state.count }, (_, i) => i + 1);
    return { items: ids.slice((page - 1) * page_size, page * page_size).map((id) => ({ id })), total: state.count, page, page_size };
  });
  return { fn, state };
}

describe("usePagedFetch", () => {
  it("loads page 1 and moves between pages", async () => {
    const { fn } = endpoint(25);
    const { result } = renderHook(() => usePagedFetch((paging, s) => fn(paging, s), [], 10));
    await waitFor(() => expect(result.current.rows).toHaveLength(10));
    expect(result.current).toMatchObject({ page: 1, total: 25, pageSize: 10 });

    act(() => result.current.setPage(3));
    await waitFor(() => expect(result.current.rows.map((r) => r.id)).toEqual([21, 22, 23, 24, 25]));
    expect(fn).toHaveBeenLastCalledWith({ page: 3, page_size: 10 }, expect.anything());
  });

  it("goes back to page 1 when the search or filters change, without requesting the old page again", async () => {
    const { fn } = endpoint(25);
    const { result, rerender } = renderHook(({ search }) => usePagedFetch((paging, s) => fn({ search, ...paging }, s), [search], 10),
      { initialProps: { search: "" } });
    await waitFor(() => expect(result.current.rows).not.toBeNull());
    act(() => result.current.setPage(2));
    await waitFor(() => expect(result.current.page).toBe(2));

    fn.mockClear();
    rerender({ search: "ana" });
    expect(result.current.page).toBe(1);
    await waitFor(() => expect(fn).toHaveBeenCalled());
    expect(fn.mock.calls.map(([args]) => args)).toEqual([{ search: "ana", page: 1, page_size: 10 }]);
  });

  it("steps back to the new last page when the current page became empty", async () => {
    const { fn, state } = endpoint(21);
    const { result } = renderHook(() => usePagedFetch((paging, s) => fn(paging, s), [], 10));
    await waitFor(() => expect(result.current.rows).not.toBeNull());
    act(() => result.current.setPage(3));
    await waitFor(() => expect(result.current.rows.map((r) => r.id)).toEqual([21]));

    state.count = 20; // the only row on page 3 was deleted
    act(() => result.current.refetch());
    await waitFor(() => expect(result.current.page).toBe(2));
    await waitFor(() => expect(result.current.rows).toHaveLength(10));
  });

  it("stays on page 1 when the list is simply empty", async () => {
    const { fn } = endpoint(0);
    const { result } = renderHook(() => usePagedFetch((paging, s) => fn(paging, s), [], 10));
    await waitFor(() => expect(result.current.rows).toEqual([]));
    expect(result.current.page).toBe(1);
    expect(fn).toHaveBeenCalledTimes(1);
  });
});
