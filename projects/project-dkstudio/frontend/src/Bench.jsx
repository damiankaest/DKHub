import React, { useEffect, useRef, useState } from 'react';
import { Button } from '@dkforge/ui';
import { Check, FolderPlus, ImagePlus, Lightbulb, LoaderCircle, Pencil, Plus, Sparkles, Trash2, X } from 'lucide-react';
import { Dialog } from './Controls';
import { Decisions } from './Concept';
import { contribute, loadWorkshop } from './ideas';

const tools = {
  summary: 'Gedanken zusammenfassen', structure: 'Gedanken ordnen',
  technical: 'Technische Frage', detail: 'Teilidee vertiefen', suggest: 'Ergänzungen vorschlagen',
};
const pictureUrl = (work, item) => `/api/ideas/${work.idea.id}/entries/${item.id}/picture?v=${work.revision}`;

function Composer({ work, item, busy, save, cancel, changed }) {
  const [body, setBody] = useState(item?.body ?? '');
  const [section, setSection] = useState(item?.section ?? '');
  const [grouping, setGrouping] = useState(!!section);
  const [picture, setPicture] = useState();
  const [error, setError] = useState('');
  const input = useRef(null);
  const preview = picture === undefined && item?.has_picture ? pictureUrl(work, item) : picture;
  const valid = !!(body.trim() || preview);
  const modified = body !== (item?.body ?? '') || section !== (item?.section ?? '') || picture !== undefined;
  useEffect(() => { changed(modified); }, [changed, modified]);

  function attach(file) {
    if (!file) return;
    if (!['image/png','image/jpeg','image/webp'].includes(file.type) || file.size > 4194304) {
      setError('Bitte JPEG, PNG oder WebP bis 4 MiB auswählen.');
      return;
    }
    const reader = new FileReader();
    reader.onload = () => { setPicture(reader.result); setError(''); };
    reader.onerror = () => setError('Das Bild konnte nicht gelesen werden.');
    reader.readAsDataURL(file);
  }

  return <form className="work-panel thought-form" onSubmit={event => {
    event.preventDefault();
    if (valid && !busy) save({ body, section, picture: picture ? picture.split(',')[1] : picture });
  }}>
    <textarea aria-label="Gedanke" placeholder="Was möchtest du festhalten?" rows={3}
      maxLength={6000} disabled={busy} value={body} onChange={event => setBody(event.target.value)}
      onPaste={event => { if (event.clipboardData.files[0]) attach(event.clipboardData.files[0]); }}
      onKeyDown={event => {
        if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) event.currentTarget.form.requestSubmit();
      }} />
    {preview && <div className="attachment"><img alt="Bildvorschau" src={preview} />
      <button type="button" disabled={busy} aria-label="Bild entfernen" onClick={() => setPicture(null)}><X size={18}/></button>
    </div>}
    {error && <p role="alert">{error}</p>}
    {grouping && <input className="group-input" list="sections" placeholder="Gruppe wählen oder neu benennen"
      aria-label="Gruppe" maxLength={80} disabled={busy} value={section} onChange={event => setSection(event.target.value)} />}
    <div className="thought-actions">
      <input hidden ref={input} type="file" accept="image/png,image/jpeg,image/webp"
        onChange={event => { attach(event.target.files[0]); event.target.value = ''; }} />
      <button type="button" disabled={busy} onClick={() => input.current.click()}><ImagePlus size={18}/>Bild</button>
      <button type="button" disabled={busy} aria-pressed={grouping}
        onClick={() => { if (grouping) setSection(''); setGrouping(!grouping); }}>
        <FolderPlus size={18}/>Gruppe
      </button>
      {cancel && <button type="button" disabled={busy} onClick={cancel}>Abbrechen</button>}
      <Button type="submit" disabled={!valid || busy}><Plus size={17}/>{item ? 'Speichern' : 'Hinzufügen'}</Button>
    </div>
  </form>;
}

function Assistant({ work, busy, send, changed }) {
  const [tool, setTool] = useState('summary');
  const [request, setRequest] = useState('');
  const required = !['summary','structure'].includes(tool);
  useEffect(() => { changed(!!request.trim()); }, [request, changed]);
  return <form className="work-form" onSubmit={event => { event.preventDefault(); send({ tool, request }); }}>
    <label>Aufgabe<select value={tool} disabled={busy} onChange={event => setTool(event.target.value)}>
      {Object.entries(tools).map(([id, name]) => <option value={id} key={id}>{name}</option>)}
    </select></label>
    <label>{required ? 'Deine konkrete Frage oder Teilidee' : 'Schwerpunkt (optional)'}
      <textarea rows={4} maxLength={6000} disabled={busy} required={required}
        value={request} onChange={event => setRequest(event.target.value)} />
    </label>
    <p>OpenAI erhält die Idee, gespeicherte Konzepttexte und frühere Entscheidungen. Bilder bleiben hier. Du entscheidest, was du übernimmst.</p>
    {!work.available && <p>Die KI ist derzeit nicht verbunden. Nach der Aktivierung kannst du die Anfrage starten.</p>}
    <Button type="submit" disabled={busy || (required && !request.trim())}>
      {busy ? <><LoaderCircle size={16} className="spin"/>Entwurf entsteht …</> : 'KI anfragen'}
    </Button>
  </form>;
}

export function Bench({ work, setData, busy, setBusy, setDrafting, notify }) {
  const [dialog, setDialog] = useState(null);
  const [error, setError] = useState(null);
  const [version, reset] = useState(0);
  const [editDirty, setEditDirty] = useState(false);
  const [draft, setDraft] = useState(false);
  useEffect(() => { setDrafting(draft || editDirty); }, [draft, editDirty, setDrafting]);
  const entries = work.entries ?? [];
  const thoughts = entries.filter(entry => entry.confirmed);
  const pending = entries.filter(entry => !entry.confirmed);
  const groups = [...new Set(thoughts.map(entry => entry.section))];
  const item = dialog?.item;

  function open(type, item) {
    setError(null);
    setEditDirty(false);
    setDialog(type ? { type, item } : null);
  }

  async function run(path, fields, message, method) {
    setBusy(true);
    setError(null);
    try {
      const updated = path === null ? await loadWorkshop(work.idea.id) : await contribute(work, path, fields, method);
      setData(updated);
      if (path === '') reset(n => n + 1);
      if (path !== null || dialog?.type === 'remove') open(null);
      notify(message);
    } catch (error) {
      setError(error);
    } finally {
      setBusy(false);
    }
  }

  const alert = error && <div role="alert" className="work-error">{error.message}
    {error.status === 409 && <button disabled={busy} onClick={() => run(null, {}, 'Aktualisiert')}>Stand neu laden</button>}
  </div>;

  function renderEntry(entry) {
    return <article className={entry.tool ? 'thought ai' : 'thought'} key={entry.id}>
      <div className="thought-tools">
        <small>{entry.tool ? 'KI · ' + tools[entry.tool] : 'Eigener Gedanke'}</small>
        <button aria-label="Gedanke bearbeiten" disabled={busy} onClick={() => open('edit', entry)}><Pencil size={16}/></button>
        <button aria-label="Gedanke entfernen" disabled={busy} onClick={() => open('remove', entry)}><Trash2 size={16}/></button>
      </div>
      {entry.has_picture && <a target="_blank" rel="noreferrer" href={pictureUrl(work, entry)}>
        <img loading="lazy" src={pictureUrl(work, entry)} alt="Skizze oder Referenzbild öffnen" />
      </a>}
      {entry.body && <p>{entry.body}</p>}
      {!entry.confirmed && <Button disabled={busy} onClick={() => run('/'+entry.id+'/accept', {}, 'Entwurf übernommen')}>
        <Check size={17}/>Ins Konzept übernehmen
      </Button>}
    </article>;
  }

  return <div className="work-columns work-content">
    <div className="work-main">
      <Composer key={version} {...{work, busy}} changed={setDraft}
        save={fields => run('', fields, 'Gedanke hinzugefügt')} />
      <datalist id="sections">{groups.filter(Boolean).map(name => <option key={name}>{name}</option>)}</datalist>
      {!dialog && alert}
      <section className="thoughts" aria-label="Projektkonzept">
        <h2>Projektkonzept <span className="count">{thoughts.length}</span></h2>
        {!thoughts.length && <p>Deine Gedanken, Skizzen und Entscheidungen kommen hier zusammen.</p>}
        {groups.map(name => <section key={name}>
          {name && <h3>{name}</h3>}
          {!name && groups.length > 1 && <h3>Ohne Gruppe</h3>}
          <div className="thought-grid">{thoughts.filter(entry => entry.section === name).map(renderEntry)}</div>
        </section>)}
      </section>
    </div>
    <aside className="bench-side">
      <section className="work-panel origin"><h2><Lightbulb size={19}/>Ausgangsidee</h2>
        {work.original.title !== work.idea.title && <strong>{work.original.title}</strong>}
        <p>{work.original.description}</p>
        {work.original.description !== work.idea.description && <><h3>Aktuelle Beschreibung</h3><p>{work.idea.description}</p></>}
      </section>
      <button className="ai-tool" disabled={busy} onClick={() => open('assist')}><Sparkles size={17}/>KI-Werkzeuge</button>
      {pending.length > 0 && <section className="proposals">
        <h2>KI-Entwürfe</h2><small>Noch nicht im Konzept</small>{pending.map(renderEntry)}
      </section>}
      {(work.history.length > 0 || work.concept || work.current) && <Decisions work={work} />}
    </aside>
    {dialog && <Dialog title={{ edit: 'Gedanke bearbeiten', remove: 'Beitrag entfernen?', assist: 'KI-Werkzeuge' }[dialog.type]}
      busy={busy} onClose={() => { if (!editDirty || window.confirm('Änderungen verwerfen?')) open(null); }}>
      {dialog.type === 'assist' && <Assistant {...{work, busy}} changed={setEditDirty} send={fields => run('/assist', fields, 'KI-Entwurf bereit')} />}
      {dialog.type === 'edit' && <Composer {...{work, item, busy}} changed={setEditDirty} cancel={() => open(null)}
        save={fields => run('/'+item.id, fields, 'Gespeichert', 'PUT')} />}
      {dialog.type === 'remove' && <>
        <p>Dieser Beitrag wird mit seinem Bild endgültig entfernt.</p>
        <div className="actions"><button disabled={busy} onClick={() => open(null)}>Abbrechen</button>
          <Button disabled={busy} className="danger" onClick={() => run('/'+item.id+'/remove', {}, 'Beitrag entfernt')}>Entfernen</Button>
        </div>
      </>}
      {alert}
    </Dialog>}
  </div>;
}
