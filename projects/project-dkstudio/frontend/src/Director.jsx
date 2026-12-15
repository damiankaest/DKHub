import React, { useEffect, useRef, useState } from 'react';
import { ArrowLeft, ChevronRight, Clapperboard, Pencil, Plus, Video } from 'lucide-react';
import { api, duration, Footage } from './Footage';
import { FilmEditor, shots } from './FilmEditor';
import { ShotGuide } from './ShotGuide';
import { QuestLog } from './QuestLog';
import { Generation } from './Generation';
import './director.css';

const blank = { assets: [], takes: [] };

function Review({ film, run, save }) {
  const [changes, setChanges] = useState(null);
  const [selected, setSelected] = useState([]);
  const list = shots(film.board);
  return <details>
    <summary>Offene Anweisungen mit KI überarbeiten</summary>
    <p>Nur offene Quests ohne Aufnahmen. Aktualisierte Projekttexte und Aufgaben gehen an OpenAI. Es können Kosten entstehen.</p>
    <form onSubmit={e => {
      e.preventDefault();
      const focus = new FormData(e.target).get('focus');
      run(async () => {
        setSelected([]);
        setChanges(await api('films/' + film.id + '/review', { focus, revision: film.board.revision }));
      });
    }}>
      <label>Filmischer Schwerpunkt<input name="focus" required maxLength={300} placeholder="Zum Beispiel mehr ruhige Nahaufnahmen"/></label>
      <button>Änderungen vorschlagen</button>
    </form>
    {changes?.length === 0 && <p>Keine Änderungen vorgeschlagen.</p>}
    {changes?.map(change => {
      const q = list.find(q => q.id === change.id);
      return <label key={q.id}><input type="checkbox" checked={selected.includes(q.id)}
        onChange={e => setSelected(e.target.checked ? [...selected,q.id] : selected.filter(id => id !== q.id))}/> {q.title}
        <small>Bisher · {q.guidance.task}</small><strong>Vorschlag · {change.task}</strong></label>;
    })}
    {!!selected.length && <button className="primary" onClick={() => run(async () => {
      const next = structuredClone(film.board);
      for (const q of shots(next)) {
        if (selected.includes(q.id)) q.guidance.task = changes.find(c => c.id === q.id).task;
      }
      await save(next);
    })}>Auswahl übernehmen</button>}
  </details>;
}

export function Director({ idea, ai, dirty }) {
  const [ideas, setIdeas] = useState([]);
  const [films, setFilms] = useState([]);
  const [film, setFilm] = useState(null);
  const [media, setMedia] = useState(blank);
  const [page, setPage] = useState('home');
  const [focus, setFocus] = useState(null);
  const [edit, setEdit] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [projects, setProjects] = useState([idea.id]);
  const [title, setTitle] = useState(idea.title);
  const [target, setTarget] = useState('');
  const [brief, setBrief] = useState('');
  const [job, setJob] = useState(null);
  const active = ['running','queued'].includes(job?.state);
  const top = useRef();
  const board = film?.board;
  const list = board ? shots(board) : [];
  const quest = list.find(q => q.id && q.id === focus);
  useEffect(() => { dirty.current = !!(busy || edit); return () => { dirty.current = false; }; }, [busy, edit, dirty]);
  useEffect(() => { run(home); }, [idea.id]);
  useEffect(() => {
    if (!active || page !== 'home') return;
    let cancelled = false;
    let timer;
    async function poll() {
      try {
        const update = await api('generations/'+job.id);
        if (cancelled) return;
        if (update.state === 'done') {
          await showResult(update);
        }
        if (!cancelled) { setJob(update); setError(''); }
      } catch {
        if (!cancelled) setError('Verbindung unterbrochen. Der Status wird erneut abgefragt.');
      }
      if (!cancelled) timer = setTimeout(poll, 2500);
    }
    timer = setTimeout(poll, 1000);
    return () => { cancelled=true; clearTimeout(timer); };
  }, [active, job?.id, page]);
  useEffect(() => { if (page !== 'home') top.current?.scrollIntoView(); }, [page]);
  useEffect(() => {
    if (!focus) return;
    const row = document.getElementById('quest-'+focus);
    if (row) {
      row.closest('details').open = true;
      row.scrollIntoView({block:'start'});
    }
  }, [focus]);

  async function run(fn) {
    setError('');
    setBusy(true);
    try { await fn(); } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  async function home() {
    const [all, mine, latest] = await Promise.all([api('ideas'), api('films?project=' + idea.id), api('generations?project='+idea.id)]);
    setFilms(mine);
    setIdeas(all);
    setFilm(null);
    setFocus(null);
    setPage('home');
    setJob(latest);
    if (latest?.state === 'done' && localStorage.getItem('dk-regie-'+idea.id) === String(latest.id)) {
      await showResult(latest);
    }
  }
  async function showResult(result) {
    await open(await api('films/'+result.film_id));
    try { localStorage.removeItem('dk-regie-'+idea.id); } catch {}
  }
  async function generate(data) {
    const started = data ? await api('generations', {...data,ai:true}) : await api('generations/'+job.id+'/resume',{});
    try { localStorage.setItem('dk-regie-'+idea.id,String(started.id)); } catch {}
    setFilm(null);
    setJob(started);
    setPage('home');
    top.current?.scrollIntoView();
  }
  async function refresh(id = film?.id) {
    setMedia(await api('media?project=' + idea.id + (id ? '&film=' + id : '')));
  }
  async function open(state) {
    await refresh(state.id);
    setFilm(state);
    setPage('log');
  }
  async function save(nextBoard, removed = []) {
    const result = await api('films/' + film.id, { board: nextBoard, removed }, 'PUT');
    setFilm(result);
    if (removed.length) await refresh();
  }
  function status(value) {
    const copy = structuredClone(board);
    shots(copy).find(q => q.id === focus).status = value;
    run(() => save(copy));
  }
  function editor(kind, parent, item) {
    return <button aria-label={item.id ? item.title + ' bearbeiten' : item.title} onClick={() => setEdit({ kind, parent, item })}>
      {item.id ? <Pencil size={16}/> : <><Plus size={16}/>{item.title}</>}
    </button>;
  }
  const materials = <Footage key={focus || page} {...{ media, ideas, run, quest }} refresh={() => refresh()}
    projects={film?.projects || [idea.id]} project={idea.id}/>;

  return <section className="regie" ref={top}>
    {error && <p role="alert">{error}</p>}
    {busy && <p role="status">Bitte warten …</p>}
    <fieldset disabled={busy}>
      {page !== 'home' && <button className="quiet" onClick={() => {
        if (quest) setFocus(null);
        else if (page === 'preview') setPage('new');
        else if (page === 'media' && film?.id) setPage('log');
        else run(home);
      }}><ArrowLeft size={17}/>{quest || (page === 'media' && film?.id) ? 'Questlog' : page === 'preview' ? 'Plan anpassen' : 'Filmproduktionen'}</button>}

      {page === 'home' && <>
        <small>{idea.title} · Projekt #{idea.id}</small>
        <div className="film-row"><h2>Filmproduktionen</h2>
          <button disabled={active} onClick={() => {setTitle(idea.title);setProjects([idea.id]);setBrief('');setTarget('');setPage('new');}}>Neuer Film</button>
          <button onClick={() => run(async () => { await refresh(); setPage('media'); })}><Video size={18}/>Medien-Inbox</button>
        </div>
        {!active && ai && <article>
          <h3>Deine Idee als Film</h3>
          <p>Die KI plant und prüft das Storyboard und speichert es als neuen Film. Bestehende Filme bleiben erhalten.</p>
          <small>Idee, bisheriges Konzept und bestätigte Beiträge gehen an OpenAI. Mehrere kostenpflichtige Anfragen.</small>
          <button className="primary" onClick={() => run(() => generate({title:idea.title,projects:[idea.id]}))}>
            <Clapperboard size={17}/>Questlog mit KI planen</button>
          <small>Für Wunschlänge, zusätzliche Angaben und weitere Ideen wähle „Neuer Film“.</small>
        </article>}
        {!ai && <p>KI derzeit nicht verfügbar. Unter „Neuer Film“ kannst du die lokale Vorlage verwenden.</p>}
        {job && <Generation job={job} ai={ai} resume={() => run(() => generate())} show={() => run(() => showResult(job))}/>}
        {films.map(f => <button className="quest-line" key={f.id} onClick={() => run(async () => open(await api('films/' + f.id)))}>
          {f.title}<small>Ziel · {duration(f.target)}</small><ChevronRight/></button>)}
      </>}
      {page === 'new' && <form onSubmit={e => {
        e.preventDefault();
        const individual = ai && e.nativeEvent.submitter?.value === 'ai';
        run(async () => {
          const data = { title, projects, brief, target: target ? Math.round(target*60) : null };
          if (individual) return generate(data);
          const preview = await api('films/preview', data);
          setFilm(preview);
          setPage('preview');
        });
      }}>
        <h2>Neuer Film</h2>
        <label>Filmtitel<input value={title} onChange={e => setTitle(e.target.value)} required maxLength={300}/></label>
        <label>Wunschlänge in Minuten<input type="number" step="0.1" min="0.1" max="1440"
          placeholder="Automatisch empfehlen" value={target} onChange={e => setTarget(e.target.value)}/></label>
        <label>Was soll im Film vorkommen?
          <textarea value={brief} rows={5} maxLength={6000} onChange={e => setBrief(e.target.value)}
            placeholder="Welcher Zustand ist heute sichtbar? Welche Schritte stehen an? Was ist bereits erledigt?"/>
          <small>Optional · Ein Schritt pro Zeile. Diese Angaben ergänzen die bestätigten Projekttexte nur für den Film.</small>
        </label>
        <h3>Projekte im Film</h3>
        {ideas.map(i => <label key={i.id}><input type="checkbox" checked={projects.includes(i.id)} disabled={i.id === idea.id}
          onChange={e => setProjects(e.target.checked ? [...projects,i.id] : projects.filter(x => x !== i.id))}/> {i.title} · #{i.id}</label>)}
        {ai ? <article>
          <h3>Dein Film als Questlog</h3>
          <p>Die KI plant passende Akte, prüft, welche Momente fehlen, und erklärt dir jede Aufnahme.</p>
          <small>Übermittelt Idee, frühere Zusammenfassung, bestätigte Entscheidungen, Beiträge und Filmnotizen an OpenAI. Mehrere kostenpflichtige Anfragen.</small>
          <button type="submit" className="primary" value="ai"><Clapperboard size={17}/>Questlog mit KI planen</button>
        </article> : <p>KI derzeit nicht verfügbar. Du kannst mit einer allgemeinen Vorlage beginnen.</p>}
        <button type="submit" value="local">Lokale Vorlage ohne KI</button>
      </form>}
      {page === 'media' && materials}
      {['preview','log'].includes(page) &&
        <QuestLog key={film.id || 'preview'} {...{ film, idea, ideas, media, setPage, setFocus, run, editor, setEdit, save, open, ai }}
          variant={() => {
            if (film.id) {
              setTitle(board.title);
              setTarget(Math.round(board.target / 6) / 10);
              setProjects([...new Set([idea.id,...film.projects])]);
              setBrief(film.analysis.brief || '');
            }
            setPage('new');
          }}
          accept={() => run(async () => {
            const { projects, revisions, analysis, ai, brief } = film;
            const saved = await api('films', { projects, revisions, analysis, ai, brief, board });
            setFilm(saved);
            setPage('log');
            await refresh(saved.id);
          })} active={quest} detail={quest && <div className="quest-panel">
        <div className="shot-tools">
          <button onClick={() => document.getElementById('recordings-'+quest.id)?.scrollIntoView()}><Video size={16}/>Zu den Aufnahmen</button>
          {board.acts.flatMap(a => a.scenes).filter(s => s.quests.includes(quest)).map(s =>
            <React.Fragment key={s.id}>{editor('quests',s.id,quest)}</React.Fragment>)}
        </div>
        <ShotGuide quest={quest}/>
        {film.pictures.filter(p => p.id === quest.guidance.picture).map(p =>
          <img key={p.id} style={{ maxWidth:'100%', maxHeight:'45vh', objectFit:'contain' }}
            src={'/api/ideas/' + p.idea_id + '/entries/' + p.id + '/picture'} alt={p.caption || 'Referenz aus der Werkstatt'}/>)}
        {quest.interval_days > 0 && <p>Alle {quest.interval_days} Tage · Gleiche Kameraposition verwenden. Erst nach dem letzten Termin abschließen.</p>}
        <div className="film-row">
          <button className="primary" onClick={() => status(quest.status === 'open' ? 'done' : 'open')}>
            {quest.status === 'open' ? 'Quest abschließen' : 'Wieder öffnen'}</button>
          {quest.priority === 'optional' && quest.status === 'open' && <button onClick={() => status('skipped')}>Überspringen</button>}
        </div>
        <div id={'recordings-'+quest.id}>{materials}</div>
        <button onClick={() => setFocus(null)}>Quest zuklappen</button>
      </div>}>
          {film.id && ai && <Review key={board.revision} {...{film,run,save}}/>}
          {film.id && job?.film_id === film.id && <Generation job={job} ai={ai}/>}
        </QuestLog>}
    </fieldset>
    {edit && <FilmEditor {...{ film, edit, save, ai }} close={() => setEdit(null)}/>}
  </section>;
}
