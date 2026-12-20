import { expect, test } from "@playwright/test";

// Demo accounts from `python -m app.seed --demo-users` (development only).
const PASSWORD = "WorkforceOS-demo-2026";

async function signIn(page, email) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel(/^Password/).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("button", { name: /Account menu for/ })).toBeVisible();
}

test("a signed-out visitor is sent to sign-in and comes back afterwards", async ({ page }) => {
  await page.goto("/employees");
  await expect(page).toHaveURL(/\/login\?next=%2Femployees/);
  await page.getByLabel("Email").fill("admin@demo.example.com");
  await page.getByLabel(/^Password/).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/employees$/);
  await expect(page.getByRole("heading", { name: "Employees" })).toBeVisible();
});

test("a wrong password is refused", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Email").fill("admin@demo.example.com");
  await page.getByLabel(/^Password/).fill("not-the-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page).toHaveURL(/\/login/);
});

test("the employee table is paged by the server", async ({ page }) => {
  await signIn(page, "admin@demo.example.com");
  const firstPage = page.waitForResponse((r) => r.url().includes("/api/employees?") && r.url().includes("page=1"));
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Employees" }).click();
  const body = await (await firstPage).json();
  expect(body.total).toBeGreaterThan(10); // the sample data has more than one page

  const pager = page.getByRole("navigation", { name: "Pagination" });
  await expect(pager).toContainText(`Showing 1–10 of ${body.total}`);
  const secondPage = page.waitForResponse((r) => r.url().includes("/api/employees?") && r.url().includes("page=2"));
  await pager.getByRole("button", { name: "Next page" }).click();
  await secondPage;
  await expect(pager).toContainText("Page 2 of");
});

test("each role sees only its part of the app", async ({ page }) => {
  await signIn(page, "employee@demo.example.com");
  const nav = page.getByRole("navigation", { name: "Main navigation" });
  await expect(nav.getByRole("link", { name: "My profile" })).toBeVisible();
  await expect(nav.getByRole("link", { name: "Employees" })).toHaveCount(0);
  await expect(nav.getByRole("link", { name: "Users" })).toHaveCount(0);

  await page.goto("/admin/users");
  await expect(page.getByText("You don't have access to this page")).toBeVisible();
});

test("signing out ends the session", async ({ page }) => {
  await signIn(page, "recruiter@demo.example.com");
  await page.getByRole("button", { name: /Account menu for/ }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login/);
  await page.goto("/jobs");
  await expect(page).toHaveURL(/\/login\?next=%2Fjobs/);
});
