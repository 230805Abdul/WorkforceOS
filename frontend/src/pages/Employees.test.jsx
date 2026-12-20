import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Employees from "./Employees";
import { api } from "../services/api";
import { useAuth } from "../auth/AuthContext";
import { MetaProvider } from "../lib/MetaContext";
import { ToastProvider } from "../components/ui/Toast";

vi.mock("../services/api", () => ({
  api: { employees: { list: vi.fn(), remove: vi.fn() }, departments: { list: vi.fn() } },
}));
vi.mock("../auth/AuthContext", () => ({ useAuth: vi.fn() }));

const META = { employment_statuses: ["active", "on_leave", "terminated"] };
const people = Array.from({ length: 23 }, (_, i) => ({
  id: `EMP-${5001 + i}`, employee_code: `E-${String(i + 1).padStart(4, "0")}`, first_name: "Person", last_name: `${i + 1}`,
  full_name: `Person ${i + 1}`, email: `p${i + 1}@example.com`, job_title: "Engineer", department_id: "DEP-4001",
  department: "Engineering", employment_status: "active", joining_date: "2025-01-15", is_sample: false,
}));

function serve({ page, page_size }) {
  return Promise.resolve({ items: people.slice((page - 1) * page_size, page * page_size), total: people.length, page, page_size });
}

function renderPage(permissions = ["employees:read", "employees:create", "employees:update", "employees:delete"]) {
  useAuth.mockReturnValue({ can: (p) => permissions.includes(p) });
  return render(
    <MetaProvider value={META}><ToastProvider><Employees /></ToastProvider></MetaProvider>,
  );
}

const lastQuery = () => api.employees.list.mock.calls.at(-1)[0];
const bodyRows = () => within(screen.getAllByRole("rowgroup")[1]).getAllByRole("row");

beforeEach(() => {
  api.employees.list.mockReset().mockImplementation(serve);
  api.employees.remove.mockReset();
  api.departments.list.mockReset().mockResolvedValue([{ id: "DEP-4001", name: "Engineering" }]);
});

describe("Employees page", () => {
  it("asks the server for the first page only", async () => {
    renderPage();
    await waitFor(() => expect(bodyRows()).toHaveLength(10));
    expect(lastQuery()).toMatchObject({ page: 1, page_size: 10, sort: "name", order: "asc" });
    expect(screen.getByText("23 employees")).toBeInTheDocument();
    expect(screen.getByText("Showing 1–10 of 23")).toBeInTheDocument();
  });

  it("requests the next page from the server", async () => {
    renderPage();
    await screen.findByText("Page 1 of 3");
    await userEvent.click(screen.getByRole("button", { name: "Next page" }));
    await screen.findByText("Page 2 of 3");
    expect(lastQuery()).toMatchObject({ page: 2 });
    expect(screen.getByText("Person 11")).toBeInTheDocument();
  });

  it("goes back to page 1 when the search changes", async () => {
    renderPage();
    await screen.findByText("Page 1 of 3");
    await userEvent.click(screen.getByRole("button", { name: "Next page" }));
    await screen.findByText("Page 2 of 3");

    await userEvent.type(screen.getByRole("searchbox", { name: "Search employees" }), "Person 2");
    await waitFor(() => expect(lastQuery()).toMatchObject({ search: "Person 2", page: 1 }));
  });

  it("sorting goes back to page 1 and is done by the server", async () => {
    renderPage();
    await screen.findByText("Page 1 of 3");
    await userEvent.click(screen.getByRole("button", { name: "Next page" }));
    await screen.findByText("Page 2 of 3");
    await userEvent.click(screen.getByRole("button", { name: /Joined/ }));
    await waitFor(() => expect(lastQuery()).toMatchObject({ sort: "joining_date", order: "desc", page: 1 }));
  });

  it("hides the add, edit and delete buttons without those permissions", async () => {
    renderPage(["employees:read"]);
    await waitFor(() => expect(bodyRows()).toHaveLength(10));
    expect(screen.queryByRole("button", { name: /Add employee/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Delete Person 1$/ })).not.toBeInTheDocument();
  });

  it("deletes an employee after confirmation and reloads the page", async () => {
    api.employees.remove.mockResolvedValue(null);
    renderPage();
    await waitFor(() => expect(bodyRows()).toHaveLength(10));
    const calls = api.employees.list.mock.calls.length;
    await userEvent.click(screen.getByRole("button", { name: "Delete Person 1" }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: /delete/i }));
    expect(api.employees.remove).toHaveBeenCalledWith("EMP-5001");
    await waitFor(() => expect(api.employees.list.mock.calls.length).toBeGreaterThan(calls));
    expect(await screen.findByText("Person 1's record was deleted.")).toBeInTheDocument();
  });
});
