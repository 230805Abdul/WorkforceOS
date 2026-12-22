import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import MyLeave from "./MyLeave";
import { api } from "../services/api";
import { ToastProvider } from "../components/ui/Toast";
import { ApiError } from "../services/api";

vi.mock("../services/api", () => {
  class ApiError extends Error {
    constructor(message, { code } = {}) { super(message); this.code = code; }
  }
  return { ApiError, api: { me: { leave: vi.fn(), requestLeave: vi.fn(), cancelLeave: vi.fn() }, leave: { types: vi.fn() } } };
});

const TYPES = [{ id: "LVT-8001", name: "Annual leave", code: "ANNUAL", days_per_year: 20, is_paid: true, is_active: true }];
const pending = { id: "LVR-9001", leave_type: "Annual leave", start_date: "2099-03-01", end_date: "2099-03-05", days: 5,
  status: "pending", decided_by: null, decision_note: null };
const MINE = {
  year: 2099, employee_id: "EMP-5003", requests: [pending],
  balances: [{ leave_type_id: "LVT-8001", leave_type: "Annual leave", is_paid: true, allowance: 20, used: 0, pending: 5, remaining: 15 }],
};

const renderPage = () => render(<ToastProvider><MyLeave /></ToastProvider>);

beforeEach(() => {
  api.me.leave.mockReset().mockResolvedValue(MINE);
  api.leave.types.mockReset().mockResolvedValue(TYPES);
  api.me.requestLeave.mockReset().mockResolvedValue({ ...pending, id: "LVR-9002", days: 1 });
  api.me.cancelLeave.mockReset().mockResolvedValue({ ...pending, status: "cancelled" });
});

describe("My leave page", () => {
  it("shows balances and requests", async () => {
    renderPage();
    const balances = await screen.findByLabelText("Leave balances");
    expect(within(balances).getByText("15")).toBeInTheDocument();
    expect(within(balances).getByText(/of 20 left · 0 used · 5 pending/)).toBeInTheDocument();
    expect(screen.getByText("Pending")).toBeInTheDocument();
  });

  it("sends a leave request", async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Request leave" }));
    expect(screen.getByText("15 of 20 days left this year")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Send request" }));
    await waitFor(() => expect(api.me.requestLeave).toHaveBeenCalledWith(expect.objectContaining({ leave_type_id: "LVT-8001" })));
    await waitFor(() => expect(api.me.leave).toHaveBeenCalledTimes(2)); // refreshed after saving
  });

  it("cancels a pending request", async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Cancel request LVR-9001" }));
    await user.click(screen.getByRole("button", { name: "Cancel request" }));
    await waitFor(() => expect(api.me.cancelLeave).toHaveBeenCalledWith("LVR-9001"));
  });

  it("explains when no employee record is linked", async () => {
    api.me.leave.mockRejectedValue(new ApiError("No employee record is linked to your account yet.", { code: "no_employee_record" }));
    renderPage();
    expect(await screen.findByText("No employee record linked")).toBeInTheDocument();
  });
});
