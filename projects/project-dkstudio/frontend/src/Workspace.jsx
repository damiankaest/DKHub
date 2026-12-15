import React, { useEffect, useState } from 'react';
import { Button } from '@dkforge/ui';
import { Archive, ArchiveRestore, ArrowLeft, Check, LoaderCircle, Pencil, Trash2 } from 'lucide-react';
import { Covers, DeleteDialog, Dialog, LoadState, Stage, StageSelect } from './Controls';
import { changeIdea, formatDate, libraryUrl, useIdeas } from './ideas';
import { Bench } from './Bench';
import { Director } from './Director';

export function Workspace({ id, notify, dirty }) {
  const { data: work, setData, error, retry } = useIdeas(`${id}/workshop`);
  const [dialog, setDialog] = useState(null);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState('');
  const [editing, setEditing] = useState(false);
  const [drafting, setDrafting] = useState(false);
  const [directing, setDirecting] = useState(false);
  const idea = work?.idea;

  useEffect(() => { document.title = (idea?.title ?? 'Ideenwerkstatt') + ' · DKStudio'; }, [idea]);
  useEffect(() => { dirty.current = drafting || editing; }, [dirty, drafting, editing]);

  function leave(message) {
    dirty.current = false;
    notify(message);
    location.hash = libraryUrl(idea.archived);
  }

  async function archive() {
    if (drafting && !window.confirm('Ungespeicherte Eingabe verwerfen?')) return;
    setBusy('archive');
    setFailure(null);
    try {
      await changeIdea(id, { archived: !idea.archived });
      leave(idea.archived ? 'Idee wiederhergestellt' : 'Idee archiviert');
    } catch (error) {
      setFailure(error.message);
    } finally {
      setBusy('');
    }
  }

  function closeEditor() {
    setEditing(false);
    setDialog(null);
  }

  return <main className="workspace container">
    <div className="work-nav">
      <a className="back" href={libraryUrl(idea?.archived)}>
        <ArrowLeft size={17} />{idea?.archived ? 'Archiv' : 'Meine Ideen'}
      </a>
      {idea && !directing && <div className="work-management">
        <button disabled={!!busy} onClick={() => setDialog('edit')} aria-label="Idee bearbeiten">
          <Pencil size={16} /><span>Idee bearbeiten</span>
        </button>
        <button disabled={!!busy} onClick={archive} title={idea.archived ? 'Wiederherstellen' : 'Archivieren'}
          aria-label={idea.archived ? 'Wiederherstellen' : 'Archivieren'}>
          {idea.archived ? <><ArchiveRestore size={18} /><span>Wiederherstellen</span></> : <Archive size={18} />}
        </button>
        <button disabled={!!busy} onClick={() => setDialog('delete')} aria-label="Löschen" title="Löschen">
          <Trash2 size={17} />
        </button>
      </div>}
    </div>
    {!work ? <LoadState error={error} retry={retry} /> : <>
      {!directing && <div className="idea-heading">
        <h1>{idea.title}</h1>
        <Stage status={idea.status} />
        {idea.archived && <span className="archived">Archiviert</span>}
      </div>}
      {failure && <p role="alert">{failure}</p>}
      <nav className="studio-tabs" aria-label="Projektbereich">
        <button aria-pressed={!directing} onClick={() => { if (!dirty.current) setDirecting(false); }}>Werkstatt</button>
        <button aria-pressed={directing} disabled={!!busy || drafting} onClick={() => setDirecting(true)}>DKRegisseur</button>
      </nav>
      {directing ? <Director idea={idea} ai={work.available} dirty={dirty}/> :
        <Bench {...{work, setData, busy, setBusy, setDrafting, notify}} />}
      {dialog === 'edit' && <IdeaEditor {...{ idea, editing, setEditing }}
        onClose={closeEditor} onSaved={saved => {
          closeEditor();
          setData({ ...work, idea: saved, revision: work.revision + 1 });
          notify('Änderungen gespeichert');
        }} />}
      {dialog === 'delete' && <DeleteDialog idea={idea} onClose={() => setDialog(null)}
        onDeleted={() => leave('Idee gelöscht')} />}
    </>}
  </main>;
}

function IdeaEditor({ idea, editing, setEditing, onClose, onSaved }) {
  const initial = { ...idea, cover: idea.cover_selected ? idea.cover : null };
  const [values, setValues] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const changes = Object.fromEntries(['title', 'description', 'status', 'cover']
    .filter(field => values[field] !== initial[field]).map(field => [field, values[field]]));
  const changed = Object.keys(changes).length > 0;
  useEffect(() => { setEditing(changed); }, [changed, setEditing]);

  function update(field, value) {
    setValues(current => ({ ...current, [field]: value }));
    setError('');
  }
  async function save(event) {
    event.preventDefault();
    if (!changed || busy || !values.title.trim() || !values.description.trim()) return;
    setBusy(true);
    try {
      onSaved(await changeIdea(idea.id, changes));
    } catch (error) {
      setError(error.message);
      setBusy(false);
    }
  }

  return <Dialog title="Idee bearbeiten" busy={busy} onClose={() => {
    if (!editing || window.confirm('Änderungen verwerfen?')) onClose();
  }}>
    <form className="work-form" onSubmit={save} onKeyDown={event => {
      if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
        event.preventDefault();
        event.currentTarget.requestSubmit();
      }
    }}>
      <label>Titel<input value={values.title} disabled={busy} maxLength={100} required
        onChange={event => update('title', event.target.value)} /></label>
      <label>Beschreibung<textarea rows={4} value={values.description} disabled={busy} maxLength={2000}
        required onChange={event => update('description', event.target.value)} /></label>
      <div>Entwicklungsstand
        <StageSelect value={values.status} onChange={value => update('status', value)} disabled={busy} />
      </div>
      <details>
        <summary>Titelbild ändern</summary>
        <Covers value={values.cover} onChange={value => update('cover', value)} disabled={busy} />
      </details>
      <small>Erstellt am {formatDate(idea.created_at)} · Zuletzt bearbeitet am {formatDate(idea.updated_at)}</small>
      {error && <p role="alert">{error}</p>}
      <div className="actions">
        <button type="button" disabled={busy} onClick={onClose}>Abbrechen</button>
        <Button type="submit" disabled={!changed || busy || !values.title.trim() || !values.description.trim()}>
          {busy ? <LoaderCircle className="spin" size={18} /> : <Check size={18} />}Änderungen speichern
        </Button>
      </div>
    </form>
  </Dialog>;
}
