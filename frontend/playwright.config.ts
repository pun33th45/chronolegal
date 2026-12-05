import { defineConfig, devices } from '@playwright/test'

// End-to-end checks against the RUNNING app and backend (real data, nothing mocked):
// accessibility (axe), keyboard walkthrough, narrow layouts, forced colors / reduced
// motion, non-text contrast. Start the backend and `npm run dev` first, sign the test
// account in with e2e/test-account.mjs, then:
//
//   AUTH_STATE=/outside/repo/state.json CONV_FILE=/outside/repo/conversations.json \
//     npx playwright test                    # all browsers
//   ... npx playwright test --project=chromium
//
// Specs are *.e2e.ts so vitest (which runs *.test / *.spec) never picks them up.
export default defineConfig({
  testDir: './e2e/specs',
  testMatch: '**/*.e2e.ts',
  timeout: 120_000,
  expect: { timeout: 20_000 },
  fullyParallel: false,
  workers: 1, // one shared backend; keep its load (and any LLM use) low
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: process.env.BASE_URL ?? 'http://localhost:5173',
    viewport: { width: 1440, height: 900 },
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } } },
    { name: 'firefox', use: { ...devices['Desktop Firefox'], viewport: { width: 1440, height: 900 } } },
    { name: 'webkit', use: { ...devices['Desktop Safari'], viewport: { width: 1440, height: 900 } } },
  ],
  outputDir: './e2e/.results',
})
