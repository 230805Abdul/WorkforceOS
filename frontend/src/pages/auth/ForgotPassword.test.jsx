import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ForgotPassword from "./ForgotPassword";
import { api } from "../../services/api";

vi.mock("../../services/api", () => ({ api: { auth: { forgotPassword: vi.fn() } } }));

const REPLY = "If an account exists for that address, we've sent it a link to choose a new password.";

beforeEach(() => api.auth.forgotPassword.mockReset().mockResolvedValue({ detail: REPLY }));

describe("Forgot password page", () => {
  it("sends the address and shows the neutral reply", async () => {
    const user = userEvent.setup();
    render(<MemoryRouter><ForgotPassword /></MemoryRouter>);
    await user.type(screen.getByLabelText(/^Email/), "aisha@example.com");
    await user.click(screen.getByRole("button", { name: "Send reset link" }));
    await waitFor(() => expect(api.auth.forgotPassword).toHaveBeenCalledWith({ email: "aisha@example.com" }));
    expect(await screen.findByText("Check your e-mail")).toBeInTheDocument();
    expect(screen.getByText(/If an account exists/)).toBeInTheDocument();
  });

});
