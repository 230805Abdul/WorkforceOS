import { useEffect, useState } from "react";
import { useFetch } from "./useFetch";

export const PAGE_SIZE = 10;

/**
 * Like useFetch, for list endpoints paged by the server (`?page=&page_size=` → { items, total, page, page_size }).
 * `fn(paging, signal)` gets { page, page_size } to merge into its query. Changing any of `deps` (search, filters,
 * sort) goes back to page 1, in the same render, so the old page number is never requested with the new filters.
 */
export function usePagedFetch(fn, deps, pageSize = PAGE_SIZE) {
  const key = JSON.stringify(deps);
  const [position, setPosition] = useState({ key, page: 1 });
  const page = position.key === key ? position.page : 1;

  const result = useFetch((signal) => fn({ page, page_size: pageSize }, signal), [key, page, pageSize]);
  const { data } = result;

  // The last row of the last page was deleted (or filtered away elsewhere): show the new last page instead.
  useEffect(() => {
    if (data && data.items.length === 0 && data.total > 0 && page > 1) {
      setPosition({ key, page: Math.ceil(data.total / pageSize) });
    }
  }, [data, page, key, pageSize]);

  return {
    ...result,
    rows: data ? data.items : null,
    total: data ? data.total : undefined,
    page,
    pageSize,
    setPage: (p) => setPosition({ key, page: p }),
  };
}
