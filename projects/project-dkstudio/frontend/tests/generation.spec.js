import { test, expect } from '@playwright/test';

const origin = process.env.DKSTUDIO_TEST_URL;
test.skip(!origin, 'Nur für isolierte Testinstanzen.');
const scenarios = [
  ['Vom Apfel zum Mus', 'Ich koche Apfelmus aus den Äpfeln meines Gartens. Die Ernte ist vorbei und ich habe ein Foto davon.',
    'Äpfel schneiden, im Topf weich kochen und mit der Gabel zerdrücken. Ich möchte zeigen, wie sich die Konsistenz verändert, und am Ende probieren.'],
  ['Vier Wochen am Klavier', 'Ich lerne über vier Wochen die ersten acht Takte eines Stücks auf dem Klavier. Der erste Versuch ist schon aufgenommen.',
    'Jeden Sonntag filme ich dieselbe Stelle aus derselben Perspektive. Am Ende möchte ich den ersten und letzten Versuch vergleichen, auch wenn ich noch stocke.'],
  ['Mein digitales Gartenbuch', 'Ich entwickle ein einfaches Gartenbuch im Browser. Der frühe Entwurf existiert nur als Skizze.',
    'Ich will ein Eingabeformular für Pflanzen und eine lokale Suche entwickeln. Der Test ist, ob ich eine eingetragene Tomate wiederfinde. Keine Cloud und keine Bilderkennung.'],
];

test('Echte KI-Abnahme über die Oberfläche ohne manuelle Korrekturen', async ({page},info) => {
  test.skip(process.env.DKSTUDIO_REAL_AI !== '1' || info.project.name !== 'desktop', 'Kostenpflichtige Abnahme nur ausdrücklich starten.');
  test.setTimeout(90000);
  for (const [title, description, item] of scenarios) {
    await page.goto(origin+'/#/ideen');
    await page.getByLabel('Ideenbeschreibung').fill(title+'\n'+description);
    await page.getByRole('button',{name:'Idee festhalten'}).click();
    await page.getByRole('link',{name:title,exact:true}).click();
    const thought = page.getByLabel('Gedanke',{exact:true});
    await thought.fill(item);
    await page.getByRole('button',{name:'Hinzufügen'}).click();
    await expect(thought).toHaveValue('');
    await page.getByRole('button',{name:'DKRegisseur'}).click();
    const queued = page.waitForResponse(r => r.url().endsWith('/api/generations') && r.request().method()==='POST');
    await page.getByRole('button',{name:'Questlog mit KI planen'}).click();
    const job=await (await queued).json();
    expect(job.state).toBe('queued');
    await expect(page.getByLabel('Regieauftrag')).toContainText(title);
    await page.reload();
    await page.getByRole('button',{name:'DKRegisseur'}).click();
    await expect(page.getByLabel('Regieauftrag')).toContainText(title);
    console.log(title,job.project,job.id);
  }
});
