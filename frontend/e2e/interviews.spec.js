import { expect, test } from "@playwright/test";

const PASSWORD = "WorkforceOS-demo-2026"; // demo accounts from `python -m app.seed --demo-users`

async function signIn(page, email) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel(/^Password/).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("button", { name: /Account menu for/ })).toBeVisible();
}

test("a recruiter schedules an interview and the interviewer sees it", async ({ page }) => {
  await signIn(page, "recruiter@demo.example.com");
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Interviews", exact: true }).click();
  await page.getByRole("button", { name: "Schedule interview", exact: true }).click();

  const dialog = page.getByRole("dialog");
  const application = dialog.getByLabel(/^Application/);
  await expect(application.locator("option")).not.toHaveCount(1); // more than the placeholder
  const choice = await application.locator("option").nth(1).textContent();
  await application.selectOption({ index: 1 });
  // a random time next year, so repeated runs against the same database do not double-book Aisha
  const minute = String(Math.floor(Math.random() * 60)).padStart(2, "0");
  await dialog.getByLabel(/^Starts/).fill(`${new Date().getFullYear() + 1}-02-0${1 + Math.floor(Math.random() * 8)}T1${Math.floor(Math.random() * 6)}:${minute}`);
  await dialog.getByLabel("Where").fill("Room 4");
  await dialog.getByRole("group", { name: "Interviewers" }).getByLabel(/Aisha Rahman/).check();
  await dialog.getByRole("button", { name: "Schedule" }).click();
  await expect(page.getByText(/Interview with .* scheduled/)).toBeVisible();

  const candidate = choice.split(" · ")[0];
  await page.getByLabel("Filter by date").selectOption("all");
  await expect(page.getByRole("cell", { name: new RegExp(candidate) }).first()).toBeVisible();

  await page.getByRole("button", { name: /Account menu for/ }).click();
  await page.getByRole("menuitem", { name: /Sign out/ }).click();
  await signIn(page, "employee@demo.example.com");
  await page.goto("/me/interviews");
  await expect(page.getByRole("cell", { name: new RegExp(candidate) }).first()).toBeVisible();
  await expect(page.getByText("Room 4").first()).toBeVisible();
});
