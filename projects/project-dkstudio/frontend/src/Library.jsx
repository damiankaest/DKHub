import React, { useEffect, useRef, useState } from 'react';
import {
  Archive, ArchiveRestore, ArrowDownWideNarrow, ArrowUpRight, ChevronDown, Clock3, Ellipsis,
  LayoutGrid, List, SlidersHorizontal, Trash2,
} from 'lucide-react';
import { Capture } from './Capture';
import { Cover, DeleteDialog, LoadState, Stage, StageOptions } from './Controls';
import { changeIdea, covers, formatDate, ideaUrl, stages, useIdeas } from './ideas';

const sorting = {
  updated: { label: 'Zuletzt bearbeitet', compare: (a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at) },
  created: { label: 'Zuletzt erstellt', compare: (a, b) => Date.parse(b.created_at) - Date.parse(a.created_at) },
  title: { label: 'Titel A–Z', compare: (a, b) => a.title.localeCompare(b.title, 'de') },
};

function savedView() {
  try {
    return localStorage.getItem('dkstudio.view') === 'list' ? 'list' : 'grid';
  } catch {
    return 'grid';
  }
}

function Toolbar({ filter, setFilter, order, setOrder, view, setView }) {
  return <div className="toolbar">
    <div className="select-tool">
      <SlidersHorizontal size={16} />
      <span>{stages[filter]?.name ?? 'Alle Phasen'}</span><ChevronDown size={15} />
      <select aria-label="Nach Entwicklungsstand filtern" value={filter}
        onChange={event => setFilter(event.target.value)}>
        <option value="all">Alle Phasen</option>
        <StageOptions />
      </select>
    </div>
    <div className="select-tool sort">
      <ArrowDownWideNarrow size={17} />
      <span>{sorting[order].label}</span><ChevronDown size={15} />
      <select aria-label="Sortierung" value={order} onChange={event => setOrder(event.target.value)}>
        {Object.entries(sorting).map(([value, item]) =>
          <option value={value} key={value}>{item.label}</option>)}
      </select>
    </div>
    <div className="view-switch">
      <button aria-pressed={view === 'grid'} aria-label="Galerieansicht" title="Galerieansicht"
        onClick={() => setView('grid')}><LayoutGrid size={17} /></button>
      <button aria-pressed={view === 'list'} aria-label="Listenansicht" title="Listenansicht"
        onClick={() => setView('list')}><List size={19} /></button>
    </div>
  </div>;
}

function CardActions({ idea, onArchive, onDelete }) {
  const [open, setOpen] = useState(false);
  const button = useRef(null);
  const menu = useRef(null);
  useEffect(() => {
    if (!open) return;
    function outside(event) {
      if (!menu.current.contains(event.target)) setOpen(false);
    }
    document.addEventListener('pointerdown', outside);
    return () => document.removeEventListener('pointerdown', outside);
  }, [open]);

  return <div className="card-actions" ref={menu}
    onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false); }}
    onKeyDown={event => {
      if (event.key === 'Escape') { setOpen(false); button.current.focus(); }
    }}>
    <button ref={button} className="icon-btn" aria-expanded={open}
      aria-label={`Aktionen für ${idea.title}`} onClick={() => setOpen(!open)}>
      <Ellipsis size={20} />
    </button>
    {open && <div className="popup" onClick={() => setOpen(false)}>
      <a href={ideaUrl(idea.id)}><ArrowUpRight size={16} />Idee öffnen</a>
      <button onClick={onArchive}>{idea.archived ?
        <><ArchiveRestore size={16} />Wiederherstellen</> : <><Archive size={16} />Archivieren</>}</button>
      <button className="destructive" onClick={onDelete}><Trash2 size={16} />Löschen</button>
    </div>}
  </div>;
}

function IdeaCard({ idea, onArchive, onDelete }) {
  return <article className="idea-card">
    <Cover idea={idea} className="card-image" />
    <Stage status={idea.status} />
    <div className="card-info">
      <h3><a href={ideaUrl(idea.id)}>{idea.title}</a></h3>
      <time dateTime={idea.updated_at}><Clock3 size={14} />{formatDate(idea.updated_at)}</time>
    </div>
    <CardActions idea={idea} onArchive={onArchive} onDelete={onDelete} />
  </article>;
}

function Empty({ archive, filter, clearFilter }) {
  if (filter !== 'all') return <div className="empty">
    <h3>Keine Ideen in dieser Phase</h3>
    <button className="text-btn" onClick={clearFilter}>Alle Phasen anzeigen</button>
  </div>;
  if (archive) return <div className="empty">
    <Archive size={32} />
    <h3>Dein Archiv ist leer</h3>
    <p>Hier findest du Ideen, die du zur Seite gelegt hast.</p>
  </div>;
  return <div className="empty">
    <div className="frames" aria-hidden="true">
      {[1, 0, 3].map(key => <img alt="" key={key} src={covers[key].image} />)}
    </div>
    <h3>Noch keine Ideen</h3>
    <p>Halte oben deinen ersten Gedanken fest. Ein Satz genügt.</p>
  </div>;
}

export function Library({ archive, dirty, notify }) {
  const { data, setData, error, retry } = useIdeas();
  const [filter, setFilter] = useState('all');
  const [order, setOrder] = useState('updated');
  const [view, setView] = useState(savedView);
  const [pendingDelete, setPendingDelete] = useState(null);
  const [actionError, setActionError] = useState('');

  useEffect(() => { document.title = (archive ? 'Archiv' : 'Ideenwerkstatt') + ' · DKStudio'; }, [archive]);

  const ideas = data?.filter(idea => idea.archived === archive && (filter === 'all' || idea.status === filter))
    .sort(sorting[order].compare);

  function chooseView(value) {
    setView(value);
    try {
      localStorage.setItem('dkstudio.view', value);
    } catch {
      // The view switch also works when the browser blocks storage in an iframe.
    }
  }

  function created(idea) {
    setData(current => [idea, ...current]);
    setFilter('all');
    setOrder('updated');
    notify('Idee festgehalten');
  }

  async function toggleArchive(idea) {
    setActionError('');
    try {
      const saved = await changeIdea(idea.id, { archived: !idea.archived });
      setData(current => current.map(item => item.id === saved.id ? saved : item));
      notify(saved.archived ? 'Idee archiviert' : 'Idee wiederhergestellt');
    } catch (err) {
      setActionError(err.message);
    }
  }

  return <main>
    {!archive && <Capture ready={!!data} onCreated={created} dirty={dirty} />}
    <section className={`library container ${archive ? 'archive' : ''}`}>
      <div className="collection-bar">
        {archive ? <h1>Archiv</h1> : <h2>Meine Ideen</h2>}
        {ideas && <span className="count">{ideas.length}</span>}
        <Toolbar {...{ filter, setFilter, order, setOrder, view }} setView={chooseView} />
      </div>
      {actionError && <p role="alert">{actionError}</p>}
      {!data ? <LoadState error={error} retry={retry} /> :
        ideas.length ? <div className={`collection ${view}`}>
          {ideas.map(idea => <IdeaCard key={idea.id} idea={idea} onArchive={() => toggleArchive(idea)}
            onDelete={() => setPendingDelete(idea)} />)}
        </div> : <Empty archive={archive} filter={filter} clearFilter={() => setFilter('all')} />}
    </section>
    {pendingDelete && <DeleteDialog idea={pendingDelete} onClose={() => setPendingDelete(null)}
      onDeleted={() => {
        setData(current => current.filter(idea => idea.id !== pendingDelete.id));
        setPendingDelete(null);
        notify('Idee gelöscht');
      }} />}
  </main>;
}
