import { test, expect } from '@playwright/test';
import { mockCatalog } from './assistantFixture.js';

test.beforeEach(mockCatalog);

test('DKHub can be added to a phone home screen', async ({ page, request }) => {
  await page.goto('/');
  const href = await page.locator('link[rel="manifest"]').getAttribute('href');
  const manifest = await (await request.get(href)).json();
  expect(manifest).toMatchObject({ name: 'DKHub', start_url: '/', display: 'standalone' });
  for (const icon of manifest.icons) {
    const response = await request.get(icon.src);
    expect(response.ok(), icon.src).toBe(true);
    expect(response.headers()['content-type']).toContain('image/png');
  }
  expect(manifest.icons.some(icon => icon.purpose === 'maskable')).toBe(true);
  await expect(page.locator('meta[name="apple-mobile-web-app-capable"]')).toHaveAttribute('content', 'yes');
  expect((await request.get(await page.locator('link[rel="apple-touch-icon"]').getAttribute('href'))).ok()).toBe(true);
  // localhost is a secure context, so the service worker registers and takes control.
  await expect.poll(() => page.evaluate(() => navigator.serviceWorker.getRegistration().then(r => Boolean(r?.active)))).toBe(true);
});
