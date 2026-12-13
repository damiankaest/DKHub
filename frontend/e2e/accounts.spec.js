import { test, expect } from '@playwright/test';
import { mockCatalog } from './assistantFixture.js';

test.beforeEach(mockCatalog);

async function openAccount(page) {
  await page.goto('/');
  const menu = page.getByRole('button', { name: 'Navigation öffnen' });
  if (await menu.isVisible()) await menu.click();
}

test('the first admin is created once, then the token travels with API requests', async ({ page }) => {
  let session = { setup_required: true, user: null };
  let setupBody, seenToken = null;
  await page.route('**/api/accounts/session', route => route.fulfill({ json: session }));
  await page.route('**/api/auth', route => {
    seenToken = route.request().headers()['x-dkhub-session'] || null;
    return route.fulfill({ json: { password_required: !seenToken, privileged_password_required: !seenToken } });
  });
  await page.route('**/api/accounts/setup', route => {
    setupBody = route.request().postDataJSON();
    session = { setup_required: false, user: { id: 'u1', name: 'Damian', role: 'admin' } };
    return route.fulfill({ json: { token: 'tok-123', user: session.user } });
  });
  await page.route('**/api/accounts/people', route => route.fulfill({ json: { users: [session.user], invites: [] } }));
  await openAccount(page);
  await page.getByRole('button', { name: 'Konto', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Erstes Admin-Konto' })).toBeVisible();
  await page.getByLabel('Dein Name').fill('Damian');
  await page.getByLabel('Neues Passwort (mindestens 8 Zeichen)').fill('lange-passphrase');
  await page.getByLabel('Passwort wiederholen').fill('lange-passphrase');
  await page.getByLabel('Admin-Passwort aus der .env (zur Bestätigung)').fill('env-secret');
  await page.getByRole('button', { name: 'Konto anlegen' }).click();
  await expect(page.getByText('Angemeldet als')).toBeVisible();
  expect(setupBody).toEqual({ name: 'Damian', password: 'lange-passphrase', admin_password: 'env-secret' });
  expect(await page.evaluate(() => localStorage.getItem('dkhub-session'))).toBe('tok-123');
  await expect.poll(() => seenToken).toBe('tok-123');
  await expect(page.getByRole('heading', { name: 'Personen in diesem DKHub' })).toBeVisible();
});

test('an admin creates an invitation link to share', async ({ page }) => {
  const admin = { id: 'u1', name: 'Damian', role: 'admin' };
  await page.addInitScript(() => localStorage.setItem('dkhub-session', 'tok-admin'));
  await page.route('**/api/accounts/session', route => route.fulfill({ json: { setup_required: false, user: admin } }));
  await page.route('**/api/accounts/people', route => route.fulfill({ json: { users: [admin], invites: [] } }));
  let role;
  await page.route('**/api/accounts/invites', route => {
    role = route.request().postDataJSON().role;
    return route.fulfill({ json: { id: 'i1', token: 'einladung-abcdefghijklmnop', role, expires: Date.now() / 1000 + 7 * 86400 } });
  });
  await openAccount(page);
  await page.getByRole('button', { name: 'Damian', exact: true }).click();
  await page.getByRole('button', { name: 'Person einladen' }).click();
  expect(role).toBe('member');
  await expect(page.getByText(/\/einladung\/einladung-abcdefghijklmnop/)).toBeVisible();
  const whatsapp = page.getByRole('link', { name: 'Per WhatsApp senden' });
  await expect(whatsapp).toHaveAttribute('href', /^https:\/\/wa\.me\/\?text=.*%2Feinladung%2Feinladung-abcdefghijklmnop/);
});

test('an invited person picks a name and lands signed in', async ({ page }) => {
  let accepted;
  await page.route('**/api/accounts/session', route => route.fulfill({ json: { setup_required: false, user: null } }));
  await page.route('**/api/accounts/invites/einladung-abcdefghijklmnop', route => route.fulfill({ json: { role: 'member', expires: Date.now() / 1000 + 86400 } }));
  await page.route('**/api/accounts/invites/einladung-abcdefghijklmnop/accept', route => {
    accepted = route.request().postDataJSON();
    return route.fulfill({ json: { token: 'tok-lena', user: { id: 'u2', name: 'Lena', role: 'member' } } });
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/einladung/einladung-abcdefghijklmnop');
  await expect(page.getByRole('heading', { name: 'Willkommen bei DKHub' })).toBeVisible();
  await page.getByLabel('Dein Name').fill('Lena');
  await page.getByLabel('Passwort (mindestens 8 Zeichen)').fill('noch-ein-passwort');
  await page.getByRole('button', { name: 'Konto anlegen' }).click();
  await expect(page.getByRole('heading', { name: 'Willkommen bei DKHub' })).toHaveCount(0);
  expect(accepted).toEqual({ name: 'Lena', password: 'noch-ein-passwort' });
  expect(new URL(page.url()).pathname).toBe('/');
  expect(await page.evaluate(() => localStorage.getItem('dkhub-session'))).toBe('tok-lena');
  await page.getByRole('button', { name: 'Navigation öffnen' }).click();
  await expect(page.getByRole('button', { name: 'Lena', exact: true }).first()).toBeVisible();
});

test('favorites follow the signed-in person and never land in the browser', async ({ page }) => {
  const saved = [];
  await page.addInitScript(() => {
    localStorage.setItem('dkhub-session', 'tok-lena');
    localStorage.setItem('dkhub-favorites', JSON.stringify(['music']));  // A guest's list on this device.
  });
  await page.route('**/api/accounts/session', route => route.fulfill({ json: { setup_required: false, user: { id: 'u2', name: 'Lena', role: 'member' } } }));
  await page.route('**/api/accounts/favorites', route => {
    if (route.request().method() === 'PUT') { saved.push(route.request().postDataJSON().ids); return route.fulfill({ json: { ids: saved.at(-1), stored: true } }); }
    return route.fulfill({ json: { ids: ['garden'], stored: true } });
  });
  await page.goto('/');
  await expect(page.getByRole('button', { name: 'DKGarden aus Favoriten entfernen' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Musikarchiv zu Favoriten hinzufügen' })).toBeVisible();
  await page.getByRole('button', { name: 'DKCoach zu Favoriten hinzufügen' }).click();
  await expect.poll(() => saved).toEqual([['garden', 'coach']]);
  expect(await page.evaluate(() => localStorage.getItem('dkhub-favorites'))).toBe('["music"]');
});

test('the first sign-in takes over the favorites this browser had', async ({ page }) => {
  const saved = [];
  await page.addInitScript(() => {
    localStorage.setItem('dkhub-session', 'tok-new');
    localStorage.setItem('dkhub-favorites', JSON.stringify(['coach']));
  });
  await page.route('**/api/accounts/session', route => route.fulfill({ json: { setup_required: false, user: { id: 'u3', name: 'Neu', role: 'member' } } }));
  await page.route('**/api/accounts/favorites', route => {
    if (route.request().method() === 'PUT') { saved.push(route.request().postDataJSON().ids); return route.fulfill({ json: { ids: saved.at(-1), stored: true } }); }
    return route.fulfill({ json: { ids: [], stored: false } });
  });
  await page.goto('/');
  await expect.poll(() => saved).toEqual([['coach']]);
  await expect(page.getByRole('button', { name: 'DKCoach aus Favoriten entfernen' })).toBeVisible();
});

test('older invitation links with a query still work', async ({ page }) => {
  await page.route('**/api/accounts/invites/einladung-abcdefghijklmnop', route => route.fulfill({ json: { role: 'member', expires: Date.now() / 1000 + 86400 } }));
  await page.goto('/?einladung=einladung-abcdefghijklmnop');
  await expect(page.getByRole('heading', { name: 'Willkommen bei DKHub' })).toBeVisible();
});
