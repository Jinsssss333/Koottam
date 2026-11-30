import { test, expect } from "@playwright/test";
// Run only against the isolated keyless test stack described in README.
test.beforeEach(async ({ request, page, baseURL }) => {
  if (!baseURL.includes(":13000"))
    throw new Error(
      "Use the isolated test service on port 13000; tests reset its demo ledger.",
    );
  const reset = await request.post("/api/reset");
  expect(reset.ok()).toBeTruthy();
  await page.goto("/meeting");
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
  const hero = page.getByRole("heading", { name: "Every voice. Every rupee." });
  const members = page.getByRole("button", {
    name: "Members (10)",
    exact: true,
  });
  await expect(hero).toBeVisible();
  await expect(page.getByText("Demo Mode", { exact: true })).toBeVisible();
  await expect(members).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("rowheader")).toHaveCount(10);
  await expect(page.getByRole("table")).toContainText("Overdue ₹500.00");
  const overdue = page
    .getByRole("region", { name: "Group ledger" })
    .getByRole("status");
  await expect(overdue).toHaveText("2 Overdue: Radha, Geetha");
  await start(page);
  await expect(hero).toHaveCount(0);
  const sample = "Leela, 200 deposit, 10 absent fine";
  const sampleRequest = page.waitForRequest(
    (request) =>
      request.method() === "POST" && request.url().endsWith("/api/voice/parse"),
  );
  await page.getByRole("button", { name: sample, exact: true }).click();
  expect((await sampleRequest).postData()).toContain(
    `name="text"\r\n\r\n${sample}\r\n`,
  );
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
  await expect(page.getByTestId("bank-total")).toHaveCSS(
    "animation-name",
    "total-update",
  );
  const leela = page.getByRole("row", { name: /^Leela\b/ });
  await expect(leela).toHaveClass("member-updated");
  await expect(leela).not.toHaveClass("member-updated");
  const entries = page.getByRole("button", {
    name: "Today's Entries (2)",
    exact: true,
  });
  await entries.click();
  await expect(entries).toHaveAttribute("aria-pressed", "true");
  await page
    .getByRole("button", { name: "Beena, 5000 loan, 10 months", exact: true })
    .click();
  const card = page.getByRole("region", { name: "Confirm entry" });
  await expect(card.getByText("10 months", { exact: true })).toBeVisible();
  await expect(
    card.getByText("1%/mo · ₹50.00/mo", { exact: true }),
  ).toBeVisible();
  await expect(card.getByText("₹550.00/mo", { exact: true })).toBeVisible();
  await confirm(page);
  await expect(page.getByTestId("bank-total")).toHaveText("-₹4,790.00");
  await page
    .getByRole("button", { name: "Suma, 50 trip fund", exact: true })
    .click();
  await confirm(page);
  await expect(page.getByTestId("trip-total")).toHaveText("₹1,500.00");
  await expect(page.getByTestId("trip-total")).toHaveCSS(
    "animation-name",
    "total-update",
  );
  await expect(page.getByTestId("bank-total")).toHaveText("-₹4,790.00");
  await page.getByRole("button", { name: "Undo last", exact: true }).click();
  await page.getByRole("button", { name: "Undo this batch" }).click();
  await expect(page.getByTestId("trip-total")).toHaveText("₹1,450.00");
  await page
    .getByRole("button", {
      name: "Radha, 500 loan return, remark paid late",
      exact: true,
    })
    .click();
  await expect(card).toContainText("Remark: paid late");
  await confirm(page);
  await expect(overdue).toHaveText("1 Overdue: Geetha");
  await members.click();
  await expect(
    page.getByRole("rowheader", { name: "Radha", exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("rowheader", { name: /Geetha/ })).toContainText(
    "Overdue ₹500.00",
  );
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
  await expect(hero).toHaveCount(0);
  await page.getByRole("button", { name: "New meeting" }).click();
  await expect(page.getByTestId("bank-total")).toHaveText("₹0.00");
  await expect(
    page.getByRole("button", { name: "Today's Entries (0)" }),
  ).toBeVisible();
  await members.click();
  await expect(page.getByRole("table")).toContainText("₹5,000.00");
  expect(errors).toEqual([]);
});

test("disambiguation, inline edit recalculation and spoken confirm never double-save", async ({
  page,
  request,
}) => {
  await start(page);
  await page.route(
    "**/api/voice/parse",
    async (route) => {
      const response = await route.fetch();
      const draft = await response.json();
      await route.fulfill({
        status: response.status(),
        json: {
          ...draft,
          candidate_members: ["Suma", "Usha"],
          items: draft.items.map((item) => ({ ...item, confidence: "low" })),
        },
      });
    },
    { times: 1 },
  );
  await type(page, "Sma 200 deposit");
  await expect(page.getByText("Who did you mean?")).toBeVisible();
  const choices = page.getByRole("group", { name: "Choose a member" });
  await expect(choices.getByRole("button", { name: "Usha" })).toBeVisible();
  const flagged = page.locator(".draft-item").filter({ hasText: "Verify" });
  await expect(flagged).toHaveCSS("border-top-style", "dashed");
  await expect(
    page.getByRole("button", { name: "Confirm · Sheri" }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "Suma", exact: true }).click();
  await expect(choices).toHaveCount(0);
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

test("live readback survives blocked autoplay and its draft can be canceled", async ({
  page,
  request,
}) => {
  await start(page);
  const audioBase64 = Buffer.alloc(24000).toString("base64");
  await page.evaluate(() => {
    window.readbackAttempts = [];
    window.readbackPauses = 0;
    window.Audio = class {
      constructor(src) {
        this.src = src;
      }
      play() {
        const attempt = window.readbackAttempts.push(this.src);
        if (attempt === 1)
          return Promise.reject(new DOMException("Blocked", "NotAllowedError"));
        return Promise.resolve();
      }
      pause() {
        window.readbackPauses++;
      }
    };
  });
  await page.route(
    "**/api/voice/parse",
    async (route) => {
      const response = await route.fetch();
      const draft = await response.json();
      await route.fulfill({
        status: response.status(),
        json: { ...draft, ai_mode: "live", audio_base64: audioBase64 },
      });
    },
    { times: 2 },
  );
  await type(page, "Leela 200 deposit");
  const card = page.getByRole("region", { name: "Confirm entry" });
  const readAloud = card.getByRole("button", { name: "Read aloud" });
  await expect(readAloud).toBeEnabled();
  await expect(page.locator(".audio-notice")).toHaveCount(0);
  await readAloud.click();
  const speaking = page.getByRole("button", { name: /Speaking to the group/ });
  await expect(speaking).toBeVisible();
  expect(
    await page.evaluate(
      (src) => window.readbackAttempts.map((attempt) => attempt === src),
      `data:audio/wav;base64,${audioBase64}`,
    ),
  ).toEqual([true, true]);

  const mute = page.getByRole("button", { name: "Mute audio", exact: true });
  await mute.click();
  await expect(mute).toHaveAttribute("aria-pressed", "true");
  expect(await page.evaluate(() => window.readbackPauses)).toBe(1);
  await expect(speaking).toHaveCount(0);
  await expect(readAloud).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "Speak summary" }),
  ).toBeDisabled();
  await type(page, "Leela 300 deposit");
  await expect(card).toContainText("₹300.00");
  expect(await page.evaluate(() => window.readbackAttempts.length)).toBe(2);
  await mute.click();
  await expect(readAloud).toBeEnabled();

  await card.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(card).toHaveCount(0);
  const state = await (await request.get("/api/state")).json();
  expect(state.has_pending_draft).toBe(false);
  await page.getByRole("button", { name: "End meeting" }).click();
  await page.getByRole("button", { name: "Close & read summary" }).click();
  await expect(
    page.getByText("Meeting closed · all accounted for"),
  ).toBeVisible();
});

test("mute cancels browser speech and stays on after refreshing the tab", async ({
  page,
}) => {
  await page.addInitScript(() => {
    window.speechCalls = { speak: 0, cancel: 0 };
    Object.defineProperty(window, "speechSynthesis", {
      value: {
        getVoices: () => [],
        speak: () => window.speechCalls.speak++,
        cancel: () => window.speechCalls.cancel++,
      },
    });
  });
  await page.reload();
  await start(page);
  await expect
    .poll(() => page.evaluate(() => window.speechCalls.speak))
    .toBe(1);
  const mute = page.getByRole("button", { name: "Mute audio", exact: true });
  await mute.click();
  expect(await page.evaluate(() => window.speechCalls.cancel)).toBe(1);
  await type(page, "Leela 200 deposit");
  const card = page.getByRole("region", { name: "Confirm entry" });
  await expect(card).toBeVisible();
  expect(await page.evaluate(() => window.speechCalls.speak)).toBe(1);
  await page.reload();
  await expect(mute).toHaveAttribute("aria-pressed", "true");
  const readAloud = card.getByRole("button", { name: "Read aloud" });
  await expect(readAloud).toBeDisabled();
  await mute.click();
  await readAloud.click();
  expect(await page.evaluate(() => window.speechCalls.speak)).toBe(1);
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
  await page.getByRole("button", { name: "Dismiss error" }).click();
  for (const width of [320, 390, 768, 1023, 1024, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
  }
  const ledger = page.getByRole("region", { name: "Group ledger" });
  const voice = page.getByRole("region", { name: "Voice entry" });
  const footer = page.getByRole("contentinfo");
  const header = page.getByRole("banner");
  await page.setViewportSize({ width: 320, height: 768 });
  const brandRight = await header
    .locator(".brand")
    .evaluate(
      (brand) => brand.getBoundingClientRect().left + brand.scrollWidth,
    );
  const mode = header.getByText("Demo Mode");
  expect(brandRight).toBeLessThan((await mode.boundingBox()).x);
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
  const lastMobileMember = await page
    .getByRole("rowheader")
    .last()
    .boundingBox();
  expect(lastMobileMember.y + lastMobileMember.height).toBeLessThan(
    (await footer.boundingBox()).y,
  );
  await page.setViewportSize({ width: 1023, height: 768 });
  expect((await ledger.boundingBox()).y).toBeGreaterThan(
    (await voice.boundingBox()).y,
  );
  await page.setViewportSize({ width: 1024, height: 768 });
  await page.evaluate(() => window.scrollTo(0, 0));
  const voiceBox = await voice.boundingBox();
  expect((await ledger.boundingBox()).x).toBeGreaterThan(
    voiceBox.x + voiceBox.width,
  );
  const chips = voice.getByRole("group", { name: "Sample entries" });
  await expect(chips.getByRole("button")).toHaveCount(4);
  const chipBox = await chips.boundingBox();
  const micBox = await voice
    .getByRole("button", { name: "Start recording" })
    .boundingBox();
  const textBox = await voice
    .getByRole("textbox", { name: "Type an entry" })
    .boundingBox();
  expect(chipBox.y).toBeGreaterThan(micBox.y + micBox.height);
  expect(chipBox.y + chipBox.height).toBeLessThan(textBox.y);
  const lastMember = await page.getByRole("rowheader").last().boundingBox();
  expect(lastMember.y + lastMember.height).toBeLessThan(
    (await footer.boundingBox()).y,
  );
  await expect(page.getByRole("main")).toHaveCSS("padding-bottom", "112px");
  await page.evaluate(() => window.scrollBy(0, 150));
  expect((await header.boundingBox()).y).toBe(0);
  expect((await header.boundingBox()).height).toBe(64);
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
