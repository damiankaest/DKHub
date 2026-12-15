import { test, expect } from '@playwright/test';

const original = {
  id: 1, title: 'Licht am Fluss', description: 'Licht am Fluss',
  status: 'spark', archived: false, cover: 1,
  created_at: '2026-03-22T13:00:00Z', updated_at: '2026-03-22T13:00:00Z',
};

// Keep one idea across page reloads, isolated from the user's PostgreSQL database.
async function openStudio(page, { initial = null, failFirstSave = false } = {}) {
  let idea = initial;
  await page.route('**/api/ideas**', route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === '/api/ideas' && request.method() === 'GET') {
      return route.fulfill({ json: idea ? [idea] : [] });
    }
    if (path === '/api/ideas' && request.method() === 'POST') {
      if (failFirstSave) {
        failFirstSave = false;
        return route.fulfill({ status: 503, json: { detail: 'Datenbank nicht erreichbar.' } });
      }
      const input = request.postDataJSON();
      idea = { ...original, title: input.description.split('\n')[0], ...input, cover_selected: input.cover != null };
      return route.fulfill({ status: 201, json: idea });
    }
    if (idea && path === '/api/ideas/1/workshop') {
      return route.fulfill({ json: {
        idea, original: idea, mode: 'discover', revision: 0, current: null, history: [],
        finished: false, concept: null, through_step: 0, available: false,
      } });
    }
    if (!idea || path !== '/api/ideas/1') return route.fulfill({ status: 404 });
    if (request.method() === 'DELETE') {
      idea = null;
      return route.fulfill({ status: 204 });
    }
    if (request.method() === 'PATCH') idea = { ...idea, ...request.postDataJSON() };
    return route.fulfill({ json: idea });
  });
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Ideenwerkstatt');
}

async function expectNoOverflow(page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
}

test('Idee erfassen und im direkt aufrufbaren Arbeitsbereich weiterentwickeln', async ({ page }) => {
  await openStudio(page);
  await expect(page.getByRole('article')).toHaveCount(0);
  await expectNoOverflow(page);
  const capture = page.getByLabel('Ideenbeschreibung');
  await capture.fill('Blaue Stunde\nEine Aufnahme im Gegenlicht.');
  await page.getByRole('button', { name: 'Idee festhalten' }).click();
  await expect(capture).toHaveValue('');
  await expect(page.locator('article .cover-placeholder')).toHaveCount(1);
  await page.getByRole('link', { name: 'Blaue Stunde' }).click();
  await expect(page).toHaveURL(/#\/ideen\/1$/);
  const edit = page.getByRole('button', { name: 'Idee bearbeiten' });
  await expect(page.getByLabel('Gedanke', { exact: true })).toBeVisible();
  await edit.click();
  const title = page.getByRole('textbox', { name: 'Titel' });
  const description = page.getByRole('textbox', { name: 'Beschreibung' });
  const stage = page.getByRole('combobox', { name: 'Entwicklungsstand' });
  await expect(description).toHaveValue('Blaue Stunde\nEine Aufnahme im Gegenlicht.');
  await expect(stage).toHaveValue('spark');
  await expectNoOverflow(page);
  await title.fill('Sonnenaufgang');
  await description.fill('Die ersten Sonnenstrahlen hinter den Bäumen.');
  await stage.selectOption('concept');
  const saved = page.waitForResponse(r => r.url().endsWith('/api/ideas/1') && r.request().method() === 'PATCH');
  await page.getByRole('button', { name: 'Änderungen speichern' }).click();
  await saved;
  await page.reload();
  await edit.click();
  await expect(title).toHaveValue('Sonnenaufgang');
  await expect(description).toHaveValue('Die ersten Sonnenstrahlen hinter den Bäumen.');
  await expect(stage).toHaveValue('concept');
});

test('Archivieren, wiederherstellen und erst nach Bestätigung löschen', async ({ page }) => {
  await openStudio(page, { initial: original });
  const card = page.getByRole('link', { name: original.title });
  await card.click();
  await page.getByRole('button', { name: 'Archivieren', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Ideenwerkstatt');
  await expect(card).toHaveCount(0);
  await page.getByRole('link', { name: 'Archiv', exact: true }).click();
  await card.click();
  await page.getByRole('button', { name: 'Wiederherstellen' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Archiv');
  await expect(card).toHaveCount(0);
  await page.getByRole('link', { name: 'Ideenwerkstatt', exact: true }).click();
  await card.click();
  const remove = page.getByRole('button', { name: 'Löschen', exact: true });
  const dialog = page.getByRole('dialog');
  await remove.click();
  await dialog.getByRole('button', { name: 'Abbrechen' }).click();
  await expect(dialog).toBeHidden();
  await remove.click();
  const deleted = page.waitForResponse(r => r.url().endsWith('/api/ideas/1') && r.request().method() === 'DELETE');
  await dialog.getByRole('button', { name: 'Endgültig löschen' }).click();
  await deleted;
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Ideenwerkstatt');
  await expect(card).toHaveCount(0);
});

test('Bei einem Speicherfehler bleibt die Eingabe für den nächsten Versuch erhalten', async ({ page }) => {
  await openStudio(page, { failFirstSave: true });
  const capture = page.getByLabel('Ideenbeschreibung');
  const save = page.getByRole('button', { name: 'Idee festhalten' });
  await capture.fill('Sommernacht');
  await save.click();
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(capture).toHaveValue('Sommernacht');
  await save.click();
  await expect(page.getByRole('link', { name: 'Sommernacht' })).toBeVisible();
  await expect(page.getByRole('alert')).toHaveCount(0);
});

test('Titelbild und Phase wählen, filtern und im Archiv suchen', async ({ page }) => {
  await openStudio(page);
  await page.getByRole('button', { name: 'Titelbild wählen' }).click();
  await page.getByRole('button', { name: 'Wald', exact: true }).click();
  await page.getByRole('combobox', { name: 'Entwicklungsstand', exact: true }).selectOption('developing');
  const capture = page.getByLabel('Ideenbeschreibung');
  await capture.fill('Nachtzug\nAuf der Brücke im Mondschein');
  await capture.press('Control+Enter');
  const card = page.getByRole('article');
  await expect(card).toContainText('In Entwicklung');
  await expect(card.locator('img')).toHaveAttribute('src', /forest/);
  await expectNoOverflow(page);
  await page.getByLabel('Nach Entwicklungsstand filtern').selectOption('concept');
  await expect(card).toHaveCount(0);
  await page.getByRole('button', { name: 'Alle Phasen anzeigen' }).click();
  await page.getByRole('button', { name: 'Listenansicht' }).click();
  await card.getByRole('button', { name: 'Aktionen für Nachtzug' }).click();
  await card.getByRole('button', { name: 'Archivieren' }).click();
  await expect(card).toHaveCount(0);
  await page.getByRole('button', { name: 'Ideen suchen' }).click();
  await page.getByRole('searchbox').fill('mondschein');
  await page.getByRole('link', { name: 'Nachtzug Archiv' }).click();
  await expect(page.getByRole('button', { name: 'Wiederherstellen' })).toBeVisible();
});

test('Eine leere Eingabe wird abgelehnt und ein Entwurf bleibt bei abgebrochener Navigation erhalten', async ({ page }) => {
  await openStudio(page);
  const capture = page.getByLabel('Ideenbeschreibung');
  await capture.fill('  ');
  await page.getByRole('button', { name: 'Idee festhalten' }).click();
  await expect(page.getByRole('alert')).toBeVisible();
  await capture.fill('Idee in Arbeit');
  await page.getByRole('link', { name: 'DKStudio' }).click();
  const confirmation = page.waitForEvent('dialog');
  page.once('dialog', dialog => dialog.dismiss());
  await page.getByRole('link', { name: 'Archiv', exact: true }).click();
  expect((await confirmation).type()).toBe('confirm');
  await expect(capture).toHaveValue('Idee in Arbeit');
});
