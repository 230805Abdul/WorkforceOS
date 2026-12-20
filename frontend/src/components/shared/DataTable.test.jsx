import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import DataTable from "./DataTable";

const columns = [
  { key: "name", header: "Name", sortable: true },
  { key: "code", header: "Code" },
];
const rows = [{ id: 1, name: "Sales", code: "SAL" }, { id: 2, name: "Legal", code: "LEG" }];

const table = (props) => render(
  <DataTable caption="Departments" columns={columns} rows={rows} total={2} page={1} pageSize={10} onPage={vi.fn()}
    sort="name" order="asc" onSort={vi.fn()} empty={<p>Nothing here</p>} {...props} />,
);

describe("DataTable", () => {
  it("shows the rows it is given, without slicing them", () => {
    table();
    const body = screen.getAllByRole("rowgroup")[1];
    expect(within(body).getAllByRole("row")).toHaveLength(2);
    expect(screen.getByText("Legal")).toBeInTheDocument();
  });

  it("hides the pager when everything fits on one page", () => {
    table();
    expect(screen.queryByRole("navigation", { name: "Pagination" })).not.toBeInTheDocument();
  });

  it("shows where this page sits in the whole list", () => {
    table({ rows, total: 12, page: 2 });
    expect(screen.getByText("Showing 11–12 of 12")).toBeInTheDocument();
    expect(screen.getByText("Page 2 of 2")).toBeInTheDocument();
  });

  it("asks for the previous and next page, and disables the buttons at the ends", async () => {
    const onPage = vi.fn();
    const { rerender } = table({ total: 30, page: 1, onPage });
    expect(screen.getByRole("button", { name: "Previous page" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Next page" }));
    expect(onPage).toHaveBeenLastCalledWith(2);

    rerender(<DataTable caption="Departments" columns={columns} rows={rows} total={30} page={3} pageSize={10} onPage={onPage} />);
    expect(screen.getByRole("button", { name: "Next page" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Previous page" }));
    expect(onPage).toHaveBeenLastCalledWith(2);
  });

  it("disables paging while a page is loading", () => {
    table({ total: 30, page: 2, loading: true });
    expect(screen.getByRole("button", { name: "Next page" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Previous page" })).toBeDisabled();
  });

  it("sorts by a column when its header is clicked, and marks the current sort", async () => {
    const onSort = vi.fn();
    table({ onSort });
    expect(screen.getByRole("columnheader", { name: /Name/ })).toHaveAttribute("aria-sort", "ascending");
    await userEvent.click(screen.getByRole("button", { name: /Name/ }));
    expect(onSort).toHaveBeenCalledWith("name");
  });

  it("shows the empty state when nothing matches", () => {
    table({ rows: [], total: 0 });
    expect(screen.getByText("Nothing here")).toBeInTheDocument();
  });

  it("shows a loading placeholder before the first page arrives", () => {
    table({ rows: null, total: undefined, loading: true });
    expect(screen.getByRole("status", { name: "Loading" })).toBeInTheDocument();
  });

  it("shows the error with a retry button when the first load fails", async () => {
    const onRetry = vi.fn();
    table({ rows: null, error: new Error("The database is unavailable."), onRetry });
    expect(screen.getByText("The database is unavailable.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /retry|try again/i }));
    expect(onRetry).toHaveBeenCalled();
  });
});
