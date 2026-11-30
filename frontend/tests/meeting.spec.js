import { test, expect } from "@playwright/test";
// Run only against the isolated keyless test stack described in README.
test.beforeEach(async ({ request, page, baseURL }) => {
  if (!baseURL.includes(":13000"))
    throw new Error(
      "Use the isolated test service on port 13000; tests reset its demo ledger.",
    );
  const reset = await request.post("/api/reset");
  expect(reset.ok()).toBeTruthy();
  await page.goto("/");
});
async function start(page) {
  await page
    .getByRole("button", { name: "Start meeting", exact: true })
    .click();
  await expect(page.getByText("Meeting 1 in progress")).toBeVisible();
}
async function type(page, text) {
  await page.getByLabel("Type an entry").fill(text);
  await page.getByRole("button", { name: "Send entry", exact: true }).click();
}
async function confirm(page) {
  await page
    .getByRole("button", { name: "Confirm · Sheri", exact: true })
    .click();
  await expect(page.getByRole("region", { name: "Confirm entry" })).toHaveCount(
    0,
  );
}

test("keyless full meeting: drafts, exact totals, undo, export, close and rollover", async ({
  page,
  request,
}) => {
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await expect(page.getByText("Keyless demo", { exact: true })).toBeVisible();
  await start(page);
  await page.getByRole("button", { name: "Leela · ₹200 + fine" }).click();
  await expect(
    page.getByRole("region", { name: "Confirm entry" }),
  ).toBeVisible();
  expect(
    (await (await request.get("/api/state")).json()).transactions,
  ).toHaveLength(0);
  await expect(
    page.getByRole("button", { name: "End meeting" }),
  ).toBeDisabled();
  await confirm(page);
  await expect(page.getByTestId("bank-total")).toHaveText("₹210.00");
  await page.getByRole("button", { name: "Beena · ₹5,000 loan" }).click();
  await expect(
    page.getByRole("region", { name: "Confirm entry" }),
  ).toContainText("₹50.00 interest/mo");
  await expect(
    page.getByRole("region", { name: "Confirm entry" }),
  ).toContainText("₹550.00");
  await confirm(page);
  await expect(page.getByTestId("bank-total")).toHaveText("-₹4,790.00");
  await page.getByRole("button", { name: "Suma · ₹50 trip fund" }).click();
  await confirm(page);
  await expect(page.getByTestId("trip-total")).toHaveText("₹1,500.00");
  await expect(page.getByTestId("bank-total")).toHaveText("-₹4,790.00");
  await page.getByRole("button", { name: "Undo last", exact: true }).click();
  await page.getByRole("button", { name: "Undo this batch" }).click();
  await expect(page.getByTestId("trip-total")).toHaveText("₹1,450.00");
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("link", { name: "Export CSV" }).click();
  expect((await downloadPromise).suggestedFilename()).toBe(
    "koottam_sreelekshmi_lokos.csv",
  );
  await page.getByRole("button", { name: "End meeting" }).click();
  await page.getByRole("button", { name: "Close & read summary" }).click();
  await expect(
    page.getByText("Meeting closed · all accounted for"),
  ).toBeVisible();
  await page.getByRole("button", { name: "New meeting" }).click();
  await expect(page.getByTestId("bank-total")).toHaveText("₹0.00");
  await page.getByRole("button", { name: "Show members" }).click();
  await expect(page.getByRole("table")).toContainText("₹5,000.00");
  expect(errors).toEqual([]);
});

test("disambiguation, inline edit recalculation and spoken confirm never double-save", async ({
  page,
  request,
}) => {
  await start(page);
  await type(page, "Sma 200 deposit");
  await expect(page.getByText("Who did you mean?")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Confirm · Sheri" }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "Suma", exact: true }).click();
  await page.getByRole("button", { name: "Edit", exact: true }).click();
  await page.getByLabel("Entry type").selectOption("internal_loan");
  await page.getByLabel("Amount (₹)").fill("5000");
  await page.getByLabel("Months").fill("10");
  await expect(
    page.getByRole("button", { name: "Start recording", exact: true }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "Review updated draft" }).click();
  await expect(
    page.getByRole("region", { name: "Confirm entry" }),
  ).toContainText("₹550.00");
  await type(page, "sheri");
  await expect(page.getByRole("region", { name: "Confirm entry" })).toHaveCount(
    0,
  );
  const state = await (await request.get("/api/state")).json();
  expect(state.transactions).toHaveLength(1);
  expect(state.transactions[0].member).toBe("Suma");
});

test("draft survives refresh, unclear correction preserves it, cancel clears server flag", async ({
  page,
  request,
}) => {
  await start(page);
  await type(page, "Leela 200 deposit");
  await expect(
    page.getByRole("region", { name: "Confirm entry" }),
  ).toBeVisible();
  await page.reload();
  await expect(
    page.getByRole("region", { name: "Confirm entry" }),
  ).toContainText("Leela");
  await type(page, "asdf gibberish");
  await expect(
    page.getByRole("region", { name: "Confirm entry" }),
  ).toContainText("₹200.00");
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(page.getByRole("region", { name: "Confirm entry" })).toHaveCount(
    0,
  );
  const state = await (await request.get("/api/state")).json();
  expect(state.has_pending_draft).toBe(false);
  expect(state.transactions).toHaveLength(0);
});

test("rules persist, omitted defaults apply, and reset requires explicit approval", async ({
  page,
}) => {
  await page.getByRole("button", { name: "Group rules", exact: true }).click();
  await page.getByLabel("Weekly thrift").fill("300");
  await page.getByRole("button", { name: "Save rules" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await start(page);
  await type(page, "Leela deposit");
  await expect(
    page.getByRole("region", { name: "Confirm entry" }),
  ).toContainText("₹300.00");
  await confirm(page);
  await page.getByRole("button", { name: "Reset demo", exact: true }).click();
  await page.getByRole("button", { name: "Keep it as it is" }).click();
  await expect(page.getByTestId("bank-total")).toHaveText("₹300.00");
  await page.getByRole("button", { name: "Reset demo", exact: true }).click();
  await page.getByRole("button", { name: "Erase & reset demo" }).click();
  await expect(page.getByTestId("bank-total")).toHaveText("₹0.00");
  await expect(
    page.getByRole("button", { name: "Start meeting", exact: true }),
  ).toBeVisible();
});

test("orphaned pending draft can be recovered without saving money", async ({
  page,
  request,
}) => {
  await start(page);
  await type(page, "Leela 200 deposit");
  await expect(
    page.getByRole("region", { name: "Confirm entry" }),
  ).toBeVisible();
  await page.evaluate(() => sessionStorage.clear());
  await page.reload();
  await expect(
    page.getByText("An unsaved draft needs attention."),
  ).toBeVisible();
  await page.getByRole("button", { name: "Discard pending draft" }).click();
  await expect(page.getByText("An unsaved draft needs attention.")).toHaveCount(
    0,
  );
  expect(
    (await (await request.get("/api/state")).json()).transactions,
  ).toHaveLength(0);
});

test("uncertain save blocks retry until the ledger is refreshed", async ({
  page,
  request,
}) => {
  await start(page);
  await type(page, "Leela 200 deposit");
  await expect(
    page.getByRole("region", { name: "Confirm entry" }),
  ).toBeVisible();
  await page.route(
    "**/api/transactions/confirm",
    async (route) => {
      await route.fetch();
      await route.abort("failed");
    },
    { times: 1 },
  );
  await page.getByRole("button", { name: "Confirm · Sheri" }).click();
  await expect(page.getByRole("alert")).toContainText("may already have saved");
  await expect(
    page.getByRole("button", { name: "Confirm · Sheri" }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "Refresh ledger" }).click();
  await expect(page.getByTestId("bank-total")).toHaveText("₹200.00");
  await expect(page.getByRole("region", { name: "Confirm entry" })).toHaveCount(
    0,
  );
  expect(
    (await (await request.get("/api/state")).json()).transactions,
  ).toHaveLength(1);
});

test("mobile and desktop layouts fit and microphone fallback is explained", async ({
  page,
}) => {
  await page.evaluate(() => {
    window.SpeechRecognition = undefined;
    window.webkitSpeechRecognition = undefined;
  });
  await start(page);
  await page
    .getByRole("button", { name: "Start recording", exact: true })
    .click();
  await expect(page.getByRole("alert")).toContainText("speech recognition");
  for (const width of [320, 390, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: "/tmp/koottam-frontend-mobile.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: "/tmp/koottam-frontend-desktop.png",
    fullPage: true,
  });
});

test("recording stops after silence, uploads audio, and releases the microphone", async ({
  page,
  request,
}) => {
  await start(page);
  await page.route("**/api/state", async (route) => {
    const response = await route.fetch();
    const state = await response.json();
    await route.fulfill({ response, json: { ...state, ai_mode: "live" } });
  });
  await page.reload();
  await page.evaluate(() => {
    // Synthetic tone tests capture mechanics only, not speech recognition quality.
    navigator.mediaDevices.getUserMedia = async () => {
      const context = new AudioContext();
      await context.resume();
      const output = context.createMediaStreamDestination();
      const oscillator = context.createOscillator();
      const gain = context.createGain();
      gain.gain.value = 0.15;
      oscillator.connect(gain).connect(output);
      oscillator.start();
      setTimeout(() => oscillator.stop(), 600);
      window.testMicStream = output.stream;
      window.testMicContext = context;
      return output.stream;
    };
  });
  let uploaded = false;
  await page.route("**/api/voice/parse", async (route) => {
    const body = route.request().postDataBuffer();
    uploaded = body.includes(Buffer.from('name="audio"')) && body.length > 100;
    const response = await request.post("/api/voice/parse", {
      multipart: { text: "Leela 200 deposit" },
    });
    await route.fulfill({
      status: response.status(),
      json: await response.json(),
    });
  });
  await page
    .getByRole("button", { name: "Start recording", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Stop recording", exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("region", { name: "Confirm entry" })).toBeVisible(
    { timeout: 10000 },
  );
  expect(uploaded).toBe(true);
  expect(
    await page.evaluate(() =>
      window.testMicStream.getTracks().every((t) => t.readyState === "ended"),
    ),
  ).toBe(true);
  expect(
    (await (await request.get("/api/state")).json()).transactions,
  ).toHaveLength(0);
  await page.evaluate(() => window.testMicContext.close());
});
