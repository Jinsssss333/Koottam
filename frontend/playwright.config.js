import { defineConfig, devices } from "@playwright/test";
export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1,
  timeout: 30000,
  use: {
    channel: "chromium",
    baseURL: process.env.E2E_BASE_URL || "http://localhost:13000",
    ...devices["Pixel 7"],
    trace: "retain-on-failure",
  },
  reporter: "list",
});
