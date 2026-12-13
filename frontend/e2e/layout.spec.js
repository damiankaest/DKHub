import { test, expect } from '@playwright/test';
import { mockCatalog } from './assistantFixture.js';

test.beforeEach(mockCatalog);

test('the library shows every app as a grid and can switch back to scrolling rows', async ({ page }) => {
  await page.setViewportSize({ width: 1300, height: 900 });
  await page.route('**/api/apps', route => route.fulfill({ json: Array.from({ length: 9 }, (_, index) => ({
    id: 'app' + index, route: 'app' + index, name: 'App ' + index, category: 'Dienste', description: 'Test', manifest: '',
    icon: 'globe', color: 'sage', url: '/demo.html', mode: 'embed', label: 'Docker' })) }));
  await page.goto('/');
  const cards = page.locator('.card:not([hidden])');
  await expect(cards).toHaveCount(9);
  // Grid: nothing scrolls sideways, no arrows, and the cards wrap into several lines.
  const track = page.locator('.category-track');
  expect(await track.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
  await expect(page.getByRole('button', { name: /nach rechts/ })).toHaveCount(0);
  const tops = await cards.evaluateAll(list => new Set(list.map(el => Math.round(el.getBoundingClientRect().top))).size);
  expect(tops).toBeGreaterThan(1);
  await expect(page.getByRole('button', { name: 'Raster' })).toHaveAttribute('aria-pressed', 'true');
  // Rows: one scrolling line, remembered after a reload.
  await page.getByRole('button', { name: 'Reihen' }).click();
  expect(await track.evaluate(el => el.scrollWidth > el.clientWidth + 1)).toBe(true);
  await page.reload();
  await expect(page.getByRole('button', { name: 'Reihen' })).toHaveAttribute('aria-pressed', 'true');
  expect(await page.evaluate(() => localStorage.getItem('dkhub-layout'))).toBe('rows');
});
