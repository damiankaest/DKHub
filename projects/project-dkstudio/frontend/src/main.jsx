import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Archive, Check, CircleHelp, Lightbulb, Search } from 'lucide-react';
import { Cover, Dialog, LoadState } from './Controls';
import { ideaUrl, useIdeas } from './ideas';
import { Library } from './Library';
import { Workspace } from './Workspace';
import aperture from './aperture.svg';
import '@fontsource-variable/manrope';
import '@dkforge/ui/styles.css';
import './style.css';

function SearchDialog({ close }) {
  const { data, error, retry } = useIdeas();
  const [query, setQuery] = useState('');
  const input = useRef(null);
  useEffect(() => { input.current.focus(); }, []);
  const search = query.trim().toLocaleLowerCase('de');
  const results = data?.filter(idea =>
    [idea.title, idea.description].some(text => text.toLocaleLowerCase('de').includes(search)));

  return <Dialog title="Ideen suchen" onClose={close}>
    <div className="search-field">
      <Search size={19} />
      <input type="search" ref={input} value={query} aria-label="Suche"
        placeholder="In allen Ideen und im Archiv …" onChange={event => setQuery(event.target.value)} />
    </div>
    {!data ? <LoadState error={error} retry={retry} /> :
      <div className="search-results">
        {!results.length && <p>Keine passenden Ideen gefunden.</p>}
        {results.map(idea => <a key={idea.id} href={ideaUrl(idea.id)} onClick={close}>
          <Cover idea={idea} />
          <span>{idea.title}</span>
          {idea.archived && <small>Archiv</small>}
        </a>)}
      </div>}
  </Dialog>;
}

function Header({ archive }) {
  const [overlay, setOverlay] = useState(null);
  const close = () => setOverlay(null);

  useEffect(() => {
    function shortcuts(event) {
      if (document.querySelector('dialog[open]')) return;
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setOverlay('search');
      }
    }
    window.addEventListener('keydown', shortcuts);
    return () => window.removeEventListener('keydown', shortcuts);
  }, []);

  return <header className="masthead">
    <div className="container">
      <a className="brand" href="#/ideen"><img src={aperture} alt="" />DKStudio</a>
      <nav aria-label="Hauptnavigation">
        <a href="#/ideen" aria-current={!archive ? 'page' : undefined}><Lightbulb size={19} />Ideenwerkstatt</a>
        <a href="#/archiv" aria-current={archive ? 'page' : undefined}><Archive size={18} />Archiv</a>
      </nav>
      <div className="tools">
        <button className="search-btn" aria-label="Ideen suchen" onClick={() => setOverlay('search')}>
          <Search size={18} /><span>Ideen suchen</span><kbd>Strg K</kbd>
        </button>
        <button className="icon-btn" aria-label="Hilfe" title="Hilfe" onClick={() => setOverlay('help')}>
          <CircleHelp size={21} />
        </button>
      </div>
    </div>
    {overlay === 'search' && <SearchDialog close={close} />}
    {overlay === 'help' && <Dialog title="Deine Ideenwerkstatt" onClose={close}>
      <p>Die erste Zeile wird zum Titel. Über „Idee bearbeiten“ kannst du später Titel, Text, Entwicklungsstand und Titelbild ändern.</p>
      <p>Ergänze deine Gedanken und Skizzen direkt im Projekt. Mit „Gruppe“ kannst du zusammengehörige Beiträge bündeln.</p>
      <p>Die KI arbeitet nur auf Anfrage. Ihre Entwürfe bleiben getrennt, bis du sie ausdrücklich ins Konzept übernimmst.</p>
      <dl className="shortcuts">
        <dt>Ideen durchsuchen</dt><dd><kbd>Strg K</kbd></dd>
        <dt>Eingabe übernehmen</dt><dd><kbd>Strg ↵</kbd></dd>
      </dl>
      <small>Auf dem Mac verwendest du ⌘ anstelle von Strg.</small>
    </Dialog>}
  </header>;
}

function currentRoute() {
  return /^#\/(archiv|ideen\/\d+)$/.test(location.hash) ? location.hash : '#/ideen';
}

function App() {
  const [hash, setHash] = useState(currentRoute);
  const [toast, setToast] = useState(null);
  const dirty = useRef(false);
  const archive = hash === '#/archiv';
  const id = hash.match(/^#\/ideen\/(\d+)$/)?.[1];
  const notify = message => setToast({ message });

  useEffect(() => {
    function navigate(event) {
      const next = currentRoute();
      if (next === hash) return;
      if (dirty.current && !window.confirm('Ungespeicherte Änderungen verwerfen?')) {
        history.replaceState(null, '', event.oldURL);
        return;
      }
      dirty.current = false;
      setHash(next);
      window.scrollTo(0, 0);
    }
    function warn(event) {
      if (dirty.current) event.preventDefault();
    }
    window.addEventListener('hashchange', navigate);
    window.addEventListener('beforeunload', warn);
    return () => {
      window.removeEventListener('hashchange', navigate);
      window.removeEventListener('beforeunload', warn);
    };
  }, [hash]);

  useEffect(() => {
    if (!toast) return;
    const timeout = setTimeout(() => setToast(null), 3000);
    return () => clearTimeout(timeout);
  }, [toast]);

  const props = { notify, dirty };
  return <>
    <Header archive={archive} />
    {id ? <Workspace key={id} id={id} {...props} /> :
      <Library key={archive} archive={archive} {...props} />}
    {toast && <div role="status" className="toast"><Check size={18} />{toast.message}</div>}
  </>;
}

createRoot(document.getElementById('root')).render(<App />);
