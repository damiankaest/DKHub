import { test, expect } from '@playwright/test';
import { mockCatalog, toggle, log, say } from './assistantFixture.js';

test.beforeEach(mockCatalog);

async function fallback(page){
  await page.addInitScript(()=>Object.defineProperty(document,'modelContext',{configurable:true,value:undefined}));
}

test('desktop assistant docks beside the live app; closing restores space, focus and history',async({page},info)=>{
  await page.setViewportSize({width:1440,height:900});await fallback(page);await page.goto('/');
  const frame=page.locator('iframe[title="Vorschau DKCoach"]');
  await expect(frame.contentFrame().getByRole('heading',{name:'Hallo aus deiner Demo-App!'})).toBeVisible();
  await frame.evaluate(el=>{el.contentWindow.sessionMark='original';});
  await toggle(page).click();
  const panel=page.getByRole('complementary',{name:'DK-Assistent'});
  await expect(panel.getByText('Hub-Werkzeuge',{exact:true})).toBeVisible();
  await expect(page.getByRole('textbox',{name:'Nachricht an DKHub'})).toBeFocused();
  await page.screenshot({path:info.outputPath('assistant-library-review.png'),animations:'disabled'});
  await say(page,'Wiederholungen');await log(page).getByRole('button',{name:'DKCoach öffnen'}).click();
  await expect(page).toHaveURL(/\/coach$/);await expect(log(page).getByText('Ich öffne DKCoach.')).toBeVisible();
  const dock=await panel.boundingBox(), viewer=await frame.boundingBox();
  expect(dock.x+dock.width).toBeCloseTo(1440,0);expect(dock.height).toBeCloseTo(900,0);
  expect(viewer.x+viewer.width).toBeLessThanOrEqual(dock.x+1);
  expect(await frame.evaluate(el=>el.contentWindow.sessionMark)).toBe('original');
  await page.screenshot({path:info.outputPath('assistant-app-review.png'),animations:'disabled'});
  await panel.getByRole('button',{name:'Chat schließen'}).click();
  await expect(toggle(page)).toBeFocused();expect((await frame.boundingBox()).width).toBeGreaterThan(viewer.width+280);
  await toggle(page).click();await expect(log(page).getByText('Ich öffne DKCoach.')).toBeVisible();
  await page.getByRole('button',{name:'Neuer Chat'}).click();
  await expect(panel.getByRole('heading',{name:'Wohin im Hub?'})).toBeVisible();
});

test('phone dialog fits the viewport, keeps the composer reachable and returns to the opened app',async({page},info)=>{
  await page.setViewportSize({width:390,height:844});await fallback(page);await page.goto('/');await toggle(page).click();
  const panel=page.getByRole('dialog',{name:'DK-Assistent'}),composer=panel.getByLabel('Nachricht an DKHub');
  await expect(panel.getByRole('heading',{name:'DK-Assistent'})).toBeFocused();
  expect(await panel.boundingBox()).toEqual({x:0,y:0,width:390,height:844});
  const box=await composer.boundingBox();expect(box.y+box.height).toBeLessThan(844);
  await page.screenshot({path:info.outputPath('assistant-mobile-review.png'),animations:'disabled'});
  await composer.focus();await page.setViewportSize({width:390,height:550});
  await expect.poll(async()=>{const r=await composer.boundingBox();return r.y+r.height;}).toBeLessThan(550);
  await page.keyboard.press('Escape');await expect(toggle(page)).toBeFocused();
  await toggle(page).click();await say(page,'Öffne DKCoach');
  await expect(panel).toHaveCount(0);await expect(page).toHaveURL(/\/coach$/);
  await expect(page.getByRole('button',{name:'Übersicht'})).toBeFocused();
  await toggle(page).click();await expect(log(page).getByText('Ich öffne DKCoach.')).toBeVisible();
});

test('one chat: no mode switch, no password field, commands run without any server or model',async({page})=>{
  await fallback(page);
  const serverCalls=[];
  page.on('request',r=>{if(/\/api\/(chat|assistant|mcp)\//.test(r.url())) serverCalls.push(r.url());});
  await page.goto('/');await toggle(page).click();
  const panel=page.getByRole('complementary',{name:'DK-Assistent'});
  for (const name of ['Lokal','KI-Chat','Meine Apps']) await expect(panel.getByRole('button',{name,exact:true})).toHaveCount(0);
  await expect(panel.getByLabel(/Passwort/)).toHaveCount(0);
  await expect(panel.getByRole('button',{name:'Nachricht senden'})).toBeDisabled();
  await say(page,'Wiederholungen');                      // free text: local catalog search, one thread
  await expect(log(page).getByRole('button',{name:'DKCoach öffnen'})).toBeVisible();
  await say(page,'Öffne DKGarden');                       // unambiguous command
  await expect(log(page).getByText('Ich öffne DKGarden.')).toBeVisible();
  await expect(log(page).getByText('Wiederholungen',{exact:true})).toBeVisible();   // same thread, nothing lost
  await say(page,'Öffne gibt-es-nicht');                  // an unknown name is no command: same answer as before
  await expect(log(page).getByText(/keine registrierte App für „gibt-es-nicht“/)).toBeVisible();
  expect(serverCalls).toEqual([]);
});
