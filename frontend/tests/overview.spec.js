import { expect, test } from "@playwright/test";

test.beforeEach(async ({ baseURL, request }) => {
  if (new URL(baseURL).origin !== "http://localhost:13000") {
    throw new Error(
      "Overview tests require the isolated keyless ledger on localhost:13000.",
    );
  }
  expect((await request.post("/api/reset")).ok()).toBe(true);
});

test("overview reads current group presets and links to how it works", async ({
  page,
  request,
}) => {
  const rules = {
    weekly_thrift_default: 240,
    attendance_fine: 12,
    loan_interest_monthly_pct: 1.25,
    trip_fund_opening_balance: 1670,
  };
  expect((await request.put("/api/rules", { data: rules })).ok()).toBe(true);
  await page.goto("/");
  const title = page.getByRole("heading", { level: 1 });
  await expect(title).toHaveText(/SPEAK THE MEETING\.\s*SKIP THE MATH\./i);
  const table = page
    .getByRole("table")
    .filter({ has: page.getByRole("row", { name: /trip fund/i }) });
  await expect(table.getByRole("row", { name: /thrift/i })).toContainText(
    "₹240",
  );
  await expect(table.getByRole("row", { name: /absent fine/i })).toContainText(
    "₹12",
  );
  await expect(
    table.getByRole("row", { name: /loan interest/i }),
  ).toContainText("1.25%");
  await expect(table.getByRole("row", { name: /trip fund/i })).toContainText(
    "₹1,670",
  );
  const cta = page.getByRole("link", {
    name: /^Start weekly meeting$/i,
    exact: true,
  });
  for (const width of [320, 390, 1440]) {
    await page.setViewportSize({ width, height: 800 });
    await expect(cta).toBeVisible();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
  }
  const anchor = page.getByRole("link", { name: "How it works", exact: true });
  await anchor.click();
  expect(new URL(page.url()).hash).toBe(await anchor.getAttribute("href"));
  await expect(
    page.getByRole("heading", { name: "How it works", exact: true }),
  ).toBeInViewport();
  expect((await (await request.get("/api/state")).json()).meeting_status).toBe(
    "idle",
  );
});

test("overview starts one meeting and preserves its pending draft across navigation", async ({
  page,
  request,
}) => {
  const starts = [];
  page.on("request", (r) => {
    if (
      r.method() === "POST" &&
      new URL(r.url()).pathname === "/api/meeting/start"
    )
      starts.push(r);
  });
  const cta = page.getByRole("link", {
    name: /^Start weekly meeting$/i,
    exact: true,
  });
  const back = page.getByRole("link", { name: /Overview/i });
  await page.goto("/");
  await cta.click();
  await expect(page).toHaveURL(/\/meeting\/?$/);
  await expect(page.getByText("Meeting 1 in progress")).toBeVisible();
  await page.getByLabel("Type an entry").fill("Leela 200 deposit");
  await page.getByRole("button", { name: "Send entry" }).click();
  const draft = page.getByRole("region", { name: "Confirm entry" });
  await expect(draft).toContainText("Leela");
  await back.click();
  await expect(cta).toBeVisible();
  await cta.click();
  await expect(draft).toContainText("Leela");
  await page.goBack();
  await expect(cta).toBeVisible();
  await page.goForward();
  await expect(draft).toContainText("₹200");
  expect(starts).toHaveLength(1);
  const state = await (await request.get("/api/state")).json();
  expect(state.meeting_id).toBe(1);
  expect(state.transactions).toHaveLength(0);
  expect(state.has_pending_draft).toBe(true);
});
