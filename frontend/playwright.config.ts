import { defineConfig, devices } from "@playwright/test";

// Runs against the real API serving the production build (npm run build first).
const port = Number(process.env.E2E_PORT ?? 8077);
const databaseUrl =
  process.env.E2E_DATABASE_URL ?? "postgresql+psycopg://postgres:postgres@localhost:5432/credentialing_e2e";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI
    ? [["github"], ["html", { open: "never", outputFolder: "e2e/.results/report" }]]
    : "list",
  outputDir: "e2e/.results/artifacts",
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    trace: process.env.CI ? "on-first-retry" : "off",
    launchOptions: process.env.PW_CHROMIUM_PATH ? { executablePath: process.env.PW_CHROMIUM_PATH } : {},
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: `uv run alembic upgrade head && uv run uvicorn app.main:app --port ${port}`,
    cwd: "../backend",
    url: `http://127.0.0.1:${port}/healthz`,
    timeout: 120_000,
    reuseExistingServer: false,
    env: {
      CREDVOICE_DATABASE_URL: databaseUrl,
      CREDVOICE_SERVE_FRONTEND_DIR: "../frontend/dist",
      CREDVOICE_VERIFICATION_MODE: "fixtures",
      CREDVOICE_VOICE_CHANNEL: "simulated",
      CREDVOICE_LLM_PROVIDER: "rules",
      CREDVOICE_SCHEDULER_ENABLED: "false",
    },
  },
});
