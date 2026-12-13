import { test, expect } from '@playwright/test';

// Real FastAPI + Chromium, no model configured (see jev_server.py). The chat's commands run in the browser through
// the Hub tools: native WebMCP when the browser has it, the local implementation otherwise.
for (const native of [true,false]) {
  test('commands without a model, FastAPI to '+(native?'native WebMCP':'local Hub tools'),async({page})=>{
    if(!native) await page.addInitScript(()=>Object.defineProperty(document,'modelContext',{value:undefined}));
    // Spy on calls to Chromium, preserving its actual handles, execution, and return values.
    else await page.addInitScript(()=>{
      if(window!==window.top || !document.modelContext) return;
      const proto=Object.getPrototypeOf(document.modelContext), execute=proto.executeTool;
      window.hubCalls=[];
      Object.defineProperty(proto,'executeTool',{...Object.getOwnPropertyDescriptor(proto,'executeTool'),
        value:function(tool,...args){window.hubCalls.push(tool.name);return execute.call(this,tool,...args);}});
    });
    const chatCalls=[];
    page.on('request',r=>{if(/\/api\/(chat|assistant)\//.test(r.url())) chatCalls.push(r.url());});
    await page.goto('/');
    await page.getByRole('button',{name:'DKHub Chat öffnen',exact:true}).click();
    await expect(page.getByText(native?'WebMCP':'Hub-Werkzeuge',{exact:true})).toBeVisible();
    await expect(page.getByLabel(/Passwort/)).toHaveCount(0);
    const thread=page.getByRole('log',{name:'Chatverlauf'});
    async function say(text) {
      const input=page.getByLabel('Nachricht an DKHub');
      await input.fill(text);await input.press('Enter');
    }
    await say('Öffne DKHub Demo');
    await expect(page).toHaveURL(/\/dkhub-demo$/);await expect(thread.getByText('Ich öffne DKHub Demo.')).toBeVisible();
    await say('Zuletzt geöffnet');
    await expect(thread.getByRole('button',{name:'DKHub Demo öffnen'})).toBeVisible();
    await say('Schließe die aktuelle App');
    await expect(page).toHaveURL(/\/$/);await expect(thread.getByText('Die Ansicht von DKHub Demo ist geschlossen.')).toBeVisible();
    expect(chatCalls).toEqual([]);   // no server round trip for commands
    if(native) expect(await page.evaluate(()=>window.hubCalls)).toEqual([
      'dkhub_search_apps','dkhub_open_app','dkhub_list_recent','dkhub_search_apps','dkhub_close_active_app'
    ]);
  });
}
