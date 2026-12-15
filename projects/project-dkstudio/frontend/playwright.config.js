import { defineConfig } from '@playwright/test';

const baseURL = process.env.DKSTUDIO_TEST_URL || 'http://127.0.0.1:5187';

export default defineConfig({
  testDir: './tests',
  outputDir: '../.local/playwright',
  webServer: process.env.DKSTUDIO_TEST_URL ? undefined : {
    command: 'npm run build -- --logLevel error && npm run preview -- --host 127.0.0.1 --port 5187 --strictPort',
    url: baseURL,
  },
  use: { baseURL, browserName: 'chromium', trace: 'retain-on-failure' },
  projects: [
    { name: 'desktop', use: { viewport: { width: 1366, height: 850 } } },
    { name: 'mobile', use: { viewport: { width: 360, height: 800 }, isMobile: true, hasTouch: true } },
  ],
});
