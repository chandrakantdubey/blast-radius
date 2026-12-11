import { defineConfig } from "@playwright/test";

// Starts the real backend on a scratch copy of data/demo.rl and serves the built UI from it.
// Run `npm run build` first. Set PW_CHROMIUM to use a system Chromium instead of a downloaded one.
// PW_BASE_URL runs the suite against a deployed copy instead (imports are skipped: it is read-only).
const external = process.env.PW_BASE_URL;

export default defineConfig({
  testDir: "e2e",
  timeout: 60_000,
  use: {
    baseURL: external ?? "http://127.0.0.1:8765",
    launchOptions: process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {},
  },
  webServer: external
    ? undefined
    : {
    command:
      "cp ../data/demo.rl ${TMPDIR:-/tmp}/br-e2e.rl && cd ../backend && uv run python -m blast_radius serve --store ${TMPDIR:-/tmp}/br-e2e.rl --port 8765",
    url: "http://127.0.0.1:8765/api/health",
    timeout: 120_000,
    reuseExistingServer: false,
  },
});
