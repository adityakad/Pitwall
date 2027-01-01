import { defineConfig, devices } from "@playwright/test";

// Two modes:
// - default: the built app against e2e/mock-api.mjs (no Gemini, no index), in CI on every push
// - E2E_BASE_URL set: a smoke test against a deployed site (real API, real Gemini call)
const deployed = process.env.E2E_BASE_URL;
const CI = !!process.env.CI;
const MOCK_PORT = 8787;
const APP_PORT = 3100;

export default defineConfig({
  testDir: "e2e",
  timeout: deployed ? 180_000 : 30_000,
  expect: { timeout: deployed ? 120_000 : 10_000 },
  retries: CI ? 1 : 0,
  reporter: CI ? [["github"], ["list"]] : "list",
  use: {
    baseURL: deployed ?? `http://localhost:${APP_PORT}`,
    trace: "off",
    screenshot: "only-on-failure",
    // CI machines have no GPU: draw the 3D scene in software, and only when it changes
    launchOptions: { args: ["--enable-unsafe-swiftshader"] },
    contextOptions: { reducedMotion: "reduce" },
  },
  projects: [
    deployed
      ? { name: "smoke", testMatch: /smoke\.spec\.ts/, use: { ...devices["Desktop Chrome"] } }
      : { name: "app", testIgnore: /smoke\.spec\.ts/, use: { ...devices["Desktop Chrome"] } },
  ],
  webServer: deployed
    ? undefined
    : [
        {
          command: `node e2e/mock-api.mjs ${MOCK_PORT}`,
          url: `http://localhost:${MOCK_PORT}/health`,
          reuseExistingServer: !CI,
        },
        {
          command: `npm run build && npm run start -- -p ${APP_PORT}`,
          url: `http://localhost:${APP_PORT}`,
          timeout: 240_000,
          reuseExistingServer: !CI,
          env: {
            NEXT_PUBLIC_API_URL: `http://localhost:${MOCK_PORT}`,
            CHECKS_URL: `http://localhost:${MOCK_PORT}/checks`,
            SITE_URL: `http://localhost:${APP_PORT}`,
            NEXT_DIST_DIR: ".next-e2e",
            NEXT_TELEMETRY_DISABLED: "1",
          },
        },
      ],
});
