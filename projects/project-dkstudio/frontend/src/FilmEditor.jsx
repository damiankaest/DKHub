import React, { useState } from 'react';
import { Dialog } from './Controls';
import { api } from './Footage';

export const labels = {
  function: 'Filmische Funktion', framing: 'Einstellungsgröße', position: 'Kameraposition',
  angle: 'Blickwinkel', height:'Kamerahöhe', motion: 'Bewegung', composition: 'Bildaufbau', light: 'Licht', sound: 'Ton',
  timing:'Wann filmen?',
  mode: 'Aufnahmemodus', reason: 'Warum diese Aufnahme?', reference: 'Referenz oder Anschlussnotiz',
};

export const priorities = { normal: 'Regulär', critical: 'Zeitkritisch', optional: 'Optional' };
export const states = { open: 'Offen', skipped: 'Übersprungen', done: 'Fertig' };
export const scenes = board => board.acts.flatMap(a => a.scenes);
export const shots = board => scenes(board).flatMap(s => s.quests);

function Field({ item, name, title, change, limit = 300, optional = false, number, min = 1 }) {
  const props = { required: !optional, value: item[name], onChange: e => change(name,
    number && e.target.value !== '' ? Number(e.target.value) : e.target.value) };
  return <label>{title}{number ? <input type="number" min={min} max={number} {...props}/> :
    <textarea rows={limit > 300 || name === 'task' ? 3 : 2} maxLength={limit} {...props}/>}</label>;
}

export function FilmEditor({ film, edit, close, save, ai }) {
  const { kind, parent, item } = edit;
  const board = film.board;
  const groups = kind === 'acts' ? [{ id: 0, title: board.title, acts: board.acts }] :
    kind === 'scenes' ? board.acts : scenes(board);
  const [draft, setDraft] = useState(item);
  const [target, setTarget] = useState(parent);
  const siblings = groups.find(g => g.id === target)[kind].filter(i => i.id !== item.id);
  const [index, setIndex] = useState(item.id ? groups.find(g => g.id === target)[kind].findIndex(i => i.id === item.id) : siblings.length);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [suggestion, setSuggestion] = useState(null);
  const change = (key, value) => setDraft({ ...draft, [key]: value });
  const guide = (key, value) => change('guidance', { ...draft.guidance, [key]: value });

  async function submit(remove) {
    const next = structuredClone(board);
    const parents = kind === 'acts' ? [{ id: 0, acts: next.acts }] : kind === 'scenes' ? next.acts : scenes(next);
    const old = parents.find(g => g.id === parent)[kind];
    if (item.id) old.splice(old.findIndex(i => i.id === item.id), 1);
    if (!remove) parents.find(g => g.id === target)[kind].splice(index, 0, draft);
    const ids = new Set(shots(next).map(q => q.id));
    const removed = shots(board).map(q => q.id).filter(id => !ids.has(id));
    await save(next, removed);
    close();
  }

  async function action(fn) {
    setBusy(true);
    setError('');
    try { await fn(); } catch (e) { setError(e.message); } finally { setBusy(false); }
  }

  return <Dialog title={({ acts: 'Akt', scenes: 'Szene', quests: 'Aufnahme-Quest' })[kind]} onClose={close} busy={busy}>
    <form className="regie film-edit" onSubmit={e => { e.preventDefault(); action(() => submit(false)); }}>
      <Field item={draft} name="title" title="Titel" change={change}/>
      {kind !== 'acts' && <label>{kind === 'quests' ? 'Szene' : 'Akt'}
        <select value={target} onChange={e => { setTarget(Number(e.target.value)); setIndex(0); }}>
          {groups.map(g => <option key={g.id} value={g.id}>{g.title}</option>)}
        </select></label>}
      <label>Erzählposition<select value={index} onChange={e => setIndex(Number(e.target.value))}>
        <option value="0">An den Anfang</option>
        {siblings.map((s, i) => <option key={s.id} value={i+1}>Nach „{s.title}“</option>)}
      </select></label>
      {kind === 'acts' && <Field item={draft} name="purpose" title="Zweck" limit={2500} optional change={change}/>}
      {kind === 'quests' && <>
        <Field item={draft.guidance} name="task" title="Aufgabe" change={guide}/>
        {ai && <button type="button" disabled={busy || !draft.title.trim()} onClick={() => action(async () => {
          setSuggestion(await api('films/' + film.id + '/suggest',
            { title: draft.title, scene: target, quest: target === parent ? item.id : null, ai: true }));
        })}>KI-Vorschlag für {item.id ? 'Anweisung' : 'Anweisung und Position'}</button>}
        {suggestion && <article>
          <p>{suggestion.quest.guidance.task}</p>
          {!item.id && <p>{groups.find(g => g.id === suggestion.scene).title} · {suggestion.after ?
            'Nach ' + shots(board).find(q => q.id === suggestion.after).title : 'Am Anfang'}</p>}
          <button type="button" onClick={() => {
            guide('task', suggestion.quest.guidance.task);
            if (!item.id) {
              setTarget(suggestion.scene);
              setIndex(groups.find(g => g.id === suggestion.scene).quests.findIndex(q => q.id === suggestion.after)+1);
            }
            setSuggestion(null);
          }}>In Entwurf übernehmen</button>
        </article>}
        <label>Priorität<select value={draft.priority} onChange={e => setDraft({ ...draft,
          priority: e.target.value, status: draft.status === 'skipped' ? 'open' : draft.status })}>
          {Object.entries(priorities).map(([v, name]) => <option key={v} value={v}>{name}</option>)}
        </select></label>
        <Field item={draft} name="interval_days" title="Alle wie viele Tage? 0 für einmalig" min={0} number={36500} change={change}/>
        <div className="film-grid">
          <Field item={draft} name="raw_seconds" title="Rohmaterial (s)" number={86400} change={change}/>
          <Field item={draft} name="cut_seconds" title="Im Film (s)" number={86400} change={change}/>
        </div>
        <label><input type="checkbox" checked={draft.overlay} onChange={e => change('overlay', e.target.checked)}/> Parallel zum Hauptbild</label>
        {!!film.pictures.length && <label>Referenz aus der Werkstatt
          <select value={draft.guidance.picture || ''} onChange={e => guide('picture',Number(e.target.value) || null)}>
            <option value="">Ohne Bild</option>
            {film.pictures.map(p => <option key={p.id} value={p.id}>Bild {p.id} · {p.section} {p.caption}</option>)}
          </select>
        </label>}
        <details><summary>Kamera, Licht und Ton bearbeiten</summary>
          {Object.entries(labels).map(([key, title]) => <Field key={key} item={draft.guidance} name={key}
            title={title} change={guide} optional={['reason','reference','timing'].includes(key)} limit={['reason','reference','timing'].includes(key) ? 2500 : 300}/>)}
        </details>
      </>}
      {error && <p role="alert">{error}</p>}
      <div className="film-row">
        {item.id && <button type="button" disabled={busy} onClick={() => {
          if (confirm('Eintrag samt Unterpunkten entfernen? Aufnahmetermine und Zuordnungen entfallen. Originale bleiben in der Medien-Inbox.')) action(() => submit(true));
        }}>Entfernen</button>}
        <button className="primary" disabled={busy}>Speichern</button>
      </div>
    </form>
  </Dialog>;
}
