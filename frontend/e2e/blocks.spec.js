import { test, expect } from '@playwright/test';
import blocks from './harness/blocks.json' with { type: 'json' };

const page_ = '/e2e/harness/blocks.html';

test('a chart shows the tool values, a text summary and the same numbers as a table', async ({ page }) => {
  await page.goto(page_ + '?case=filled');
  const chart = page.getByRole('img', { name: /Höchstgewicht je Training\. 3 Werte\. Von 50 auf 57,5/ });
  await expect(chart).toBeVisible();
  await expect(chart.locator('circle')).toHaveCount(3);
  await page.getByRole('button', { name: 'Werte als Tabelle zeigen' }).click();
  const rows = page.getByRole('row');
  await expect(rows).toHaveCount(4);
  const expected = blocks.filled[0].series[0].points;
  for (const [i, point] of expected.entries()) {
    const [year, month, day] = point.x.split('-');
    await expect(rows.nth(i + 1)).toContainText(`${day}.${month}.${year}`);
    await expect(rows.nth(i + 1)).toContainText(String(point.y).replace('.', ','));
  }
  await expect(page.getByRole('button', { name: 'Werte ausblenden' })).toHaveAttribute('aria-expanded', 'true');
});

test('the chart fits a narrow column without horizontal scrolling', async ({ page }) => {
  await page.goto(page_ + '?case=filled');
  const box = await page.getByRole('img').boundingBox();
  expect(box.width).toBeLessThanOrEqual(360);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test('an empty range is plain text, no chart', async ({ page }) => {
  await page.goto(page_ + '?case=empty');
  await expect(page.getByText(/keine Einträge/)).toBeVisible();
  await expect(page.getByRole('img')).toHaveCount(0);
});

test('an ambiguous answer shows the candidates as a choice and reports only the option id', async ({ page }) => {
  await page.goto(page_ + '?case=ambiguous');
  const options = page.getByRole('group').getByRole('button');
  await expect(options).toHaveCount(blocks.ambiguous[0].options.length);
  await expect(page.getByText(/unvollständig/)).toBeVisible();
  await options.nth(1).click();
  await expect(page.getByTestId('picked')).toHaveText('o2');
});

test('without a handler the choices are disabled instead of pretending to work', async ({ page }) => {
  await page.goto(page_ + '?case=ambiguous&nochoose');
  await expect(page.getByRole('group').getByRole('button').first()).toBeDisabled();
});
