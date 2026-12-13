import { test, expect } from '@playwright/test';
import { mockCatalog, toggle, log, say } from './assistantFixture.js';
import blocks from './harness/blocks.json' with { type: 'json' };

const signedIn = { setup_required: false, user: { id: 'u1', name: 'Damian', role: 'admin' } };

async function open(page, { user = signedIn, session = true } = {}) {
  await mockCatalog({ page });
  await page.route('**/api/accounts/session', r => r.fulfill({ json: user ? signedIn : { setup_required: false, user: null } }));
  if (session) await page.addInitScript(() => localStorage.setItem('dkhub-session', 'test-token'));
  await page.goto('/');
  await toggle(page).click();
}

test('a signed-in person gets the server answer with chart, and the session travels along', async ({ page }) => {
  let request;
  await open(page);
  await page.route('**/api/chat', async route => {
    request = { headers: route.request().headers(), body: route.request().postDataJSON() };
    await route.fulfill({ json: { blocks: [{ type: 'text', text: 'Das Höchstgewicht steigt.' }, blocks.filled[0]], used: [], data: 'summary' } });
  });
  await say(page, 'Wie entwickelt sich mein Bankdrücken?');
  await expect(log(page).getByText('Das Höchstgewicht steigt.')).toBeVisible();
  await expect(log(page).getByRole('img', { name: /3 Werte/ })).toBeVisible();
  expect(request.headers['x-dkhub-session']).toBe('test-token');
  expect(request.body).toEqual({ message: 'Wie entwickelt sich mein Bankdrücken?', history: [] });
});

test('a choice goes back as its id only and the answer replaces nothing but adds a chart', async ({ page }) => {
  await open(page);
  let chosen;
  await page.route('**/api/chat', r => r.fulfill({ json: { blocks: [{ type: 'text', text: 'Bitte wähle.' },
    { type: 'choice', prompt: 'Welche Übung?', options: [{ id: 'abc123-o1', label: 'Barbell Bench Press - Medium Grip' }, { id: 'abc123-o2', label: 'Dumbbell Bench Press' }] }], used: [], data: 'summary' } }));
  await page.route('**/api/chat/choose', async route => {
    chosen = route.request().postDataJSON();
    await route.fulfill({ json: { blocks: [blocks.filled[0]], used: [], data: 'summary' } });
  });
  await say(page, 'Mein Bankdrücken bitte');
  await log(page).getByRole('button', { name: 'Barbell Bench Press - Medium Grip' }).click();
  await expect(log(page).getByRole('img', { name: /3 Werte/ })).toBeVisible();
  expect(chosen).toEqual({ id: 'abc123-o1' });
  await expect(log(page).getByText('Barbell Bench Press - Medium Grip').first()).toBeVisible(); // shown as the person's message
});

test('signed out, free questions stay local and never call the server chat', async ({ page }) => {
  const calls = [];
  await page.route('**/api/chat', r => { calls.push(r.request().url()); return r.fulfill({ status: 500, json: {} }); });
  await open(page, { user: null, session: false });
  await say(page, 'Musik');
  await expect(log(page).getByText(/Musikarchiv/).first()).toBeVisible();
  expect(calls).toEqual([]);
});

test('without a configured model the local search answers instead of an error', async ({ page }) => {
  await open(page);
  await page.route('**/api/chat', r => r.fulfill({ status: 503, json: { detail: 'Der Assistent braucht ein Sprachmodell.' } }));
  await say(page, 'Musik');
  await expect(log(page).getByText(/Musikarchiv/).first()).toBeVisible();
});

test('a server error is shown with its message and offers a retry', async ({ page }) => {
  await open(page);
  await page.route('**/api/chat', r => r.fulfill({ status: 429, json: { detail: 'Du hast gerade viele Anfragen gestellt. Warte einen Moment.' } }));
  await say(page, 'Etwas Freies');
  await expect(log(page).getByText('Du hast gerade viele Anfragen gestellt. Warte einen Moment.')).toBeVisible();
  await expect(log(page).getByRole('button', { name: 'Erneut versuchen' })).toBeVisible();
});

test('commands still run in the browser without a server call, even when signed in', async ({ page }) => {
  const calls = [];
  await page.route('**/api/chat', r => { calls.push(1); return r.fulfill({ status: 500, json: {} }); });
  await open(page);
  await say(page, 'Öffne DKGarden');
  await expect(log(page).getByText(/Ich öffne DKGarden/)).toBeVisible();
  expect(calls).toEqual([]);
});

test('a connect block shows the researched steps, opens the app page, and takes the token pasted into the chat input', async ({ page }) => {
  await open(page);
  const service = 'dkhub-' + 'b'.repeat(32);
  let sent;
  const chats = [];
  await page.route('**/api/chat', r => { chats.push(r.request().postDataJSON()); return r.fulfill({ json: { blocks: [{ type: 'text', text: 'Ich warte auf deinen Zugang.' },
    { type: 'connect', service_id: service, name: 'Mealie', prompt: 'Damit ich lesen darf, brauche ich deinen Zugang zu Mealie.',
      steps: ['Öffne dein Profil.', 'Lege unter „API-Tokens“ einen Token an.', 'Füge ihn hier ein.'], researched: true, open: { port: 21097, path: '/user/profile/api-tokens' } }], used: [], data: 'summary' } }); });
  await page.route(`**/api/access/${service}/connect`, async route => {
    sent = route.request().postDataJSON();
    await route.fulfill({ json: { connected: true, kind: 'rest', tools: [] } });
  });
  await say(page, 'Was gibt es diese Woche zu essen?');
  await expect(log(page).getByRole('listitem').filter({ hasText: 'Lege unter' })).toBeVisible();
  await expect(log(page).getByText('Vom Assistenten recherchiert – bitte prüfen.')).toBeVisible();
  await expect(log(page).getByRole('link', { name: /Mealie öffnen/ })).toHaveAttribute('href', /:21097\/user\/profile\/api-tokens$/);
  await expect(page.locator('#assistant-input')).toHaveAttribute('placeholder', /Token für Mealie/);
  await say(page, 'mealie_token_geheim123');  // pasted into the chat input itself
  await expect(log(page).getByText('Mealie ist verbunden.').first()).toBeVisible();
  expect(sent).toEqual({ token: 'mealie_token_geheim123' });
  await expect(log(page).getByText('mealie_token_geheim123')).toHaveCount(0);  // never shown in the thread
  expect(chats.length).toBe(2);                                                  // the question is asked again after connecting
  expect(JSON.stringify(chats)).not.toContain('mealie_token_geheim123');
  expect(chats[1].message).toBe('Was gibt es diese Woche zu essen?');
});

test('a connect block also takes the token in its own field and keeps it out of the chat', async ({ page }) => {
  await open(page);
  const service = 'dkhub-' + 'b'.repeat(32);
  let sent;
  await page.route('**/api/chat', r => r.fulfill({ json: { blocks: [{ type: 'connect', service_id: service, name: 'LiftTrace', prompt: 'Zugang zu LiftTrace bitte.' }], used: [], data: 'summary' } }));
  await page.route(`**/api/access/${service}/connect`, async route => { sent = route.request().postDataJSON(); await route.fulfill({ json: { connected: true, tools: [] } }); });
  await say(page, 'Letztes Workout?');
  const field = log(page).getByLabel('Zugang zu LiftTrace');
  await expect(field).toHaveAttribute('type', 'password');
  await field.fill('lt_pat_geheim123');
  await log(page).getByRole('button', { name: 'LiftTrace verbinden' }).click();
  await expect(log(page).getByText('LiftTrace ist verbunden.').first()).toBeVisible();
  expect(sent).toEqual({ token: 'lt_pat_geheim123' });
});

test('an ordinary question is not taken for a token while a connect block waits', async ({ page }) => {
  await open(page);
  const service = 'dkhub-' + 'b'.repeat(32);
  const chats = [];
  await page.route('**/api/chat', r => { chats.push(r.request().postDataJSON().message); return r.fulfill({ json: { blocks: [{ type: 'connect', service_id: service, name: 'LiftTrace', prompt: 'Zugang bitte.' }], used: [], data: 'summary' } }); });
  await say(page, 'Letztes Workout?');
  await expect(log(page).getByText('Zugang bitte.')).toBeVisible();
  await say(page, 'Doch lieber etwas anderes fragen');
  await expect.poll(() => chats).toEqual(['Letztes Workout?', 'Doch lieber etwas anderes fragen']);
});

test('the server can ask the browser to open an app, which works like the command', async ({ page }) => {
  await open(page);
  await page.route('**/api/chat', r => r.fulfill({ json: { blocks: [{ type: 'text', text: 'Ich öffne die Ansicht für dich.' }, { type: 'open_app', name: 'DKCoach' }], used: [], data: 'summary' } }));
  await say(page, 'öffne mir die ansicht');
  await expect(page).toHaveURL(/\/coach$/);
  await expect(log(page).getByText('Ich öffne die Ansicht für dich.')).toBeVisible();
});

test('a list answer is a table with folded detail lists, and a record is a card', async ({ page }) => {
  await open(page);
  await page.route('**/api/chat', r => r.fulfill({ json: { blocks: [{ type: 'text', text: 'Dein letztes Workout war Chest Day.' },
    { type: 'fields', items: [{ label: 'Date', value: '2026-12-13' }, { label: 'Name', value: 'Chest Day' }, { label: 'Completed', value: true }, { label: 'Total volume', value: 0 }] },
    { type: 'table', title: '3 Einträge', columns: ['Exercise name', 'Sets'], rows: [
      { cells: ['Cable Bench Press', 2], details: [{ title: 'Sets (2)', columns: ['Reps', 'Weight', 'Completed'], rows: [[10, 30, false], [10, 32.5, true]] }] },
      { cells: ['Cable Incline Fly', null] }] },
    { type: 'table', columns: ['Titel', 'Fällig'], rows: [{ cells: ['Müll raus', '2026-12-14T18:30:00'] }] }], used: [], data: 'summary' } }));
  await say(page, 'gib mir details zu den Übungen');
  const answer = log(page);
  await expect(answer.getByRole('columnheader', { name: 'Exercise name' })).toBeVisible();
  await expect(answer.getByRole('cell', { name: 'Cable Bench Press' })).toBeVisible();
  await expect(answer.getByText('So., 13.12.2026')).toBeVisible();     // dates as dates
  await expect(answer.getByRole('img', { name: 'ja' }).first()).toBeVisible();
  await expect(answer.getByText('14.12.2026, 18:30')).toBeVisible();   // date and time
  await expect(answer.getByText('32,5')).toBeHidden();                  // folded until opened
  await answer.getByText('Sets (2)').click();
  await expect(answer.getByText('32,5')).toBeVisible();                 // German number format
  expect(await answer.locator('details table').count()).toBe(1);
  await page.screenshot({ path: process.env.SHOT || 'test-results/table.png' });
});
