import { test, expect } from '@playwright/test';
import { mockCatalog } from './assistantFixture.js';

test.beforeEach(mockCatalog);
const id = 'e'.repeat(32);

test('a service that offers MCP can be connected with a token, on a phone', async ({ page }) => {
  let sent, header, connected = false;
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route('**/api/auth', route => route.fulfill({ json: { password_required: false } }));
  await page.route('**/api/director/list', route => route.fulfill({ json: [
    { id: 'dkhub-' + id, name: 'LiftTrace', image: 'lift:latest', state: 'running', host_port: 25000 },
    { id: 'dkhub-' + 'f'.repeat(32), name: 'Whoami', image: 'whoami:latest', state: 'running', host_port: 25001 }] }));
  await page.route('**/api/director/services/*/health?*', route => route.fulfill({ json: { status: 'reachable', http_status: 200 } }));
  await page.route('**/api/mcp/*/probe', route => route.fulfill({ json: { state: route.request().url().includes(id) ? 'available' : 'none', connected } }));
  await page.route('**/api/mcp/*/connect', route => {
    sent = route.request().postDataJSON(); header = route.request().headers()['x-dkhub-admin']; connected = true;
    return route.fulfill({ json: { connected: true, tools: [{ name: 'get_records', description: '', readOnly: true }, { name: 'log_set', description: '', readOnly: false }] } });
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'Navigation öffnen' }).click();
  await page.getByRole('button', { name: 'Dienste', exact: true }).click();
  const card = page.getByRole('article', { name: 'LiftTrace' });
  await card.getByText('Assistent (MCP)').click();
  await expect(page.getByRole('article', { name: 'Whoami' }).getByText('Assistent (MCP)')).toHaveCount(0);
  const connect = card.getByRole('button', { name: 'Verbinden und prüfen' });
  await expect(connect).toBeDisabled();
  await card.getByLabel('Admin-Passwort für App-Daten').fill('secret');
  await card.getByLabel('MCP-Token', { exact: false }).fill('lt_pat_abcdef123456');
  await connect.click();
  await expect(card.getByText('Der Assistent darf lesen: get_records')).toBeVisible();
  await expect(card.getByText('Noch nicht genutzt (schreibt oder löscht): log_set')).toBeVisible();
  expect(sent).toEqual({ token: 'lt_pat_abcdef123456' });
  expect(header).toBe('secret');
  await expect(card.getByLabel('Neuer MCP-Token', { exact: false })).toHaveValue('');
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
});
