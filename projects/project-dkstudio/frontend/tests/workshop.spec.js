import { expect, test } from '@playwright/test';

const idea = { id: 7, title: 'Spielestation', description: 'Modulare Spielestation', status: 'spark' };
const button = (page, name) => page.getByRole('button', { name, exact: true });

test('Eigene Gedanken, freie Gruppen und ausdrückliche KI-Übernahme', async ({ page }) => {
  const state = { idea, original: idea, history: [], entries: [], revision: 0, available: true };
  let requests = 0;
  await page.route('**/api/ideas/7/**', route => {
    const path = new URL(route.request().url()).pathname.split('/7/')[1];
    if (path === 'workshop') return route.fulfill({ json: state });
    const data = route.request().postDataJSON();
    expect(data.revision).toBe(state.revision);
    if (path === 'entries') state.entries.push({ id: 1, body: data.body, section: data.section, confirmed: true });
    if (path === 'entries/1') Object.assign(state.entries[0], data);
    if (path === 'entries/1/remove') state.entries.shift();
    if (path === 'entries/assist') {
      requests++;
      expect(data.tool).toBe('suggest');
      expect(data.request).toBe('Weitere Spiele?');
      state.entries.push({ id: 2, tool: data.tool, body: 'Buzzerquiz', section: '', confirmed: false });
    }
    if (path === 'entries/2/accept') state.entries[1].confirmed = true;
    state.revision++;
    return route.fulfill({ json: state });
  });
  await page.goto('/#/ideen/7');
  const concept = page.getByLabel('Projektkonzept');
  await page.getByLabel('Gedanke', { exact: true }).fill('NFC');
  await button(page, 'Gruppe').click();
  await page.getByRole('combobox').fill('Elektronik');
  await button(page, 'Hinzufügen').click();
  await expect(concept).toContainText('Elektronik');
  await button(page, 'Gedanke bearbeiten').click();
  await page.getByRole('dialog').getByRole('textbox').fill('NFC-Erkennung');
  await button(page, 'Speichern').click();
  await expect(concept).toContainText('NFC-Erkennung');
  expect(requests).toBe(0);
  await button(page, 'KI-Werkzeuge').click();
  await page.getByLabel('Aufgabe').selectOption('suggest');
  await expect(button(page, 'KI anfragen')).toBeDisabled();
  await page.getByRole('dialog').getByRole('textbox').fill('Weitere Spiele?');
  await button(page, 'KI anfragen').click();
  await expect(page.getByText('Buzzerquiz')).toBeVisible();
  await expect(concept).not.toContainText('Buzzerquiz');
  await page.reload();
  await button(page, 'Ins Konzept übernehmen').click();
  await expect(concept).toContainText('Buzzerquiz');
  await expect(concept).toContainText('KI · Ergänzungen');
  await concept.getByRole('article').filter({ hasText: 'NFC' }).getByLabel('Gedanke entfernen').click();
  await button(page, 'Entfernen').click();
  await expect(concept).not.toContainText('NFC');
  expect(requests).toBe(1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize().width);
});

test('Bearbeitung bleibt bei einem Versionskonflikt erhalten', async ({ page }) => {
  const entry = { id: 8, body: 'Platte', section: '', confirmed: true };
  const state = { idea, original: idea, history: [], entries: [entry], revision: 0 };
  await page.route('**/api/ideas/7/**', route => {
    if (route.request().method() === 'GET') return route.fulfill({ json: state });
    const data = route.request().postDataJSON();
    if (data.revision === 0) {
      state.revision++;
      return route.fulfill({ status: 409, json: { detail: 'Geändert' } });
    }
    entry.body = data.body;
    return route.fulfill({ json: state });
  });
  await page.goto('/#/ideen/7');
  await button(page, 'Gedanke bearbeiten').click();
  const field = page.getByRole('dialog').getByRole('textbox');
  await field.fill('Runde Platte');
  await button(page, 'Speichern').click();
  await button(page, 'Stand neu laden').click();
  await expect(field).toBeEnabled();
  await expect(field).toHaveValue('Runde Platte');
  await button(page, 'Speichern').click();
  await expect(page.getByLabel('Projektkonzept')).toContainText('Runde Platte');
});
