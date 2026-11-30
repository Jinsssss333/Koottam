import { expect, test } from "@playwright/test";

test("Panchasutra explains and updates its checks as money is drafted, confirmed and undone", async ({
  baseURL,
  page,
  request,
}) => {
  if (new URL(baseURL).origin !== "http://localhost:13000") {
    throw new Error(
      "Readiness tests require the isolated keyless ledger on localhost:13000.",
    );
  }
  expect((await request.post("/api/reset")).ok()).toBe(true);
  await page.goto("/meeting");

  const readiness = page.getByRole("region", { name: /Panchasutra/i });
  const score = readiness.locator(".score");
  const books = readiness.getByRole("button", { name: /Books/i });
  const savings = readiness.getByRole("button", { name: /Savings/i });
  // The seeded members already have active loans, even before the meeting opens.
  await expect(score).toHaveText(/1\s*\/\s*5/);
  await readiness.getByRole("button", { name: /Lending/i }).click();
  await expect(
    readiness.getByText(/carry an existing loan balance/i),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Start meeting", exact: true })
    .click();
  await expect(score).toHaveText(/3\s*\/\s*5/);
  await page
    .getByRole("button", {
      name: "Leela, 200 deposit, 10 absent fine",
      exact: true,
    })
    .click();
  await expect(
    page.getByRole("region", { name: "Confirm entry" }),
  ).toBeVisible();
  await expect(score).toHaveText(/2\s*\/\s*5/);
  await books.click();
  await expect(books).toHaveAttribute("aria-expanded", "true");
  await expect(
    readiness.getByText(/draft is waiting for review/i),
  ).toBeVisible();

  await page
    .getByRole("button", { name: "Confirm · Sheri", exact: true })
    .click();
  await expect(score).toHaveText(/5\s*\/\s*5/);
  await savings.click();
  await expect(savings).toHaveAttribute("aria-expanded", "true");
  await expect(
    readiness.getByText(/thrift deposits total ₹200\.00/i),
  ).toBeVisible();

  await page.getByRole("button", { name: "Undo last", exact: true }).click();
  await page.getByRole("button", { name: "Undo this batch" }).click();
  await expect(score).toHaveText(/3\s*\/\s*5/);
  await expect(
    readiness.getByText(/first confirmed thrift deposit/i),
  ).toBeVisible();
  const state = await (await request.get("/api/state")).json();
  expect(state.panchasutra.checks.savings_logged).toBe(false);
  expect(state.panchasutra.checks.repayments_tracked).toBe(false);
  expect(state.panchasutra.checks.books_balanced).toBe(true);
});
