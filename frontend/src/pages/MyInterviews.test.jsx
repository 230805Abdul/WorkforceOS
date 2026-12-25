import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import MyInterviews from "./MyInterviews";
import { api } from "../services/api";
import { ToastProvider } from "../components/ui/Toast";

vi.mock("../services/api", () => ({ api: { me: { interviews: vi.fn(), giveFeedback: vi.fn() } } }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => ({ user: { id: "USR-6005" } }) }));

const base = { id: "INT-10001", candidate_name: "Priya Raman", job_title: "Backend Engineer", kind: "video", status: "scheduled",
  location: "https://meet.example.com/x", notes: null, duration_minutes: 60, feedback_count: 0 };
const past = { ...base, starts_at: "2020-01-01T10:00:00Z", ends_at: "2020-01-01T11:00:00Z",
  panel: [{ user_id: "USR-6005", name: "Aisha Rahman" }, { user_id: "USR-6003", name: "Hugo Manager" }] };
const future = { ...past, id: "INT-10002", starts_at: "2099-01-01T10:00:00Z", ends_at: "2099-01-01T11:00:00Z" };

const renderPage = () => render(<ToastProvider><MyInterviews /></ToastProvider>);

beforeEach(() => {
  api.me.interviews.mockReset().mockResolvedValue([past, future]);
  api.me.giveFeedback.mockReset().mockResolvedValue(past);
});

describe("My interviews page", () => {
  it("offers feedback only once an interview has started", async () => {
    renderPage();
    expect(await screen.findAllByText("Priya Raman")).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: "Give feedback" })).toHaveLength(1);
    expect(screen.getByText("After the interview")).toBeInTheDocument();
    expect(screen.getAllByText("Hugo Manager")).toHaveLength(2);
    expect(screen.getAllByRole("link", { name: "Join link" })[0]).toHaveAttribute("href", "https://meet.example.com/x");
  });

  it("sends the feedback", async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Give feedback" }));
    await user.selectOptions(screen.getByLabelText(/^Rating/), "4");
    await user.selectOptions(screen.getByLabelText(/^Recommendation/), "yes");
    await user.type(screen.getByRole("textbox", { name: /^Feedback/ }), "Clear communicator.");
    await user.click(screen.getByRole("button", { name: "Save feedback" }));
    await waitFor(() => expect(api.me.giveFeedback).toHaveBeenCalledWith("INT-10001",
      { rating: 4, recommendation: "yes", feedback: "Clear communicator." }));
  });
});
