import { defineConfig, devices } from '@playwright/test';

/**
 * End-to-end tests against a running stack: the Angular app in front of the real API,
 * seeded with `manage.py seed_demo --password "$E2E_PASSWORD"`.
 */
export default defineConfig({
  testDir: './e2e',
  // The tests share one database, so they run one at a time.
  workers: 1,
  fullyParallel: false,
  forbidOnly: Boolean(process.env['CI']),
  retries: 0,
  reporter: process.env['CI'] ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: process.env['E2E_BASE_URL'] ?? 'http://localhost:4200',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    // Lets a machine without Playwright's own download use an installed Chromium.
    launchOptions: { executablePath: process.env['PLAYWRIGHT_CHROMIUM_EXECUTABLE'] ?? undefined },
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
});
