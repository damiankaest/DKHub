import React, { useState } from 'react';
import { ArrowRight, Check, ChevronDown, ChevronRight, CircleDashed, Clock3, Film, Flag, Focus,
  Layers, Plus, Repeat2, Settings2, SkipForward, Video, Zap } from 'lucide-react';
import { api, duration } from './Footage';
import { range, ShotGuide } from './ShotGuide';
import { shots, states } from './FilmEditor';
import { Dialog } from './Controls';
import { covers } from './ideas';
import './quest.css';

const count = items => items.filter(q => q.status === 'done').length;
const total = items => items.filter(q => q.status !== 'skipped').length;

const colors = ['#ffb348','#7bcfbe','#b2a1ff','#eb9070'];

function Settings({ film, ideas, ai, save, run, open, variant, editor, children }) {
  const {board, analysis, decision, timing} = film;
  const [chosen, choose] = useState(film.projects);
  const [audit, setAudit] = useState(null);
  return <section className="options">
    <div className="film-row">
      <button onClick={variant}>Neue Fassung planen</button>
      <a className="original" download href={'/api/films/'+film.id+'/export'}>Film als ZIP exportieren</a>
    </div>
    <p>Eine neue Fassung legt einen eigenen Film an. Dein bisheriger Plan bleibt erhalten.</p>
    <form onSubmit={e => {
      e.preventDefault();
      const data = new FormData(e.target);
      run(() => save({ ...board, title:data.get('title'), target:Number(data.get('goal')) }));
    }}>
      <div className="film-grid">
        <label>Filmtitel<input name="title" defaultValue={board.title} maxLength={300} required/></label>
        <label>Wunschlänge in Sekunden<input type="number" name="goal" defaultValue={board.target} min="1" max="86400" required/></label>
      </div>
      <button>Film aktualisieren</button>
    </form>
    <h3>Projekte im Film</h3>
    {ideas.map(i => <label key={i.id}><input type="checkbox" checked={chosen.includes(i.id)}
      onChange={e => choose(e.target.checked ? [...chosen,i.id] : chosen.filter(id => id !== i.id))}/> {i.title} · #{i.id}</label>)}
    <p>Quests und verknüpfte Takes bleiben erhalten. Die nächste Prüfung berücksichtigt die neue Auswahl.</p>
    <button disabled={!chosen.length} onClick={() => run(async () => open(await api('films/'+film.id+'/projects',
      { revision:board.revision, projects:chosen }, 'PUT')))}>Projekte speichern</button>
    <h3>Story prüfen</h3>
    <p>Erstentwurf · {decision.story} · Regeln {decision.version} · Empfehlung {duration(decision.recommended)}</p>
    {timing.warnings.map((w,i) => <p key={i}>{w}</p>)}
    {analysis.assumptions.map((x,i) => <p key={i}>Annahme · {x}</p>)}
    {analysis.unknown.map((x,i) => <p key={i}>Offen · {x}</p>)}
    <div className="film-row">{(ai ? [false,true] : [false]).map(use => <button key={String(use)}
      onClick={() => run(async () => setAudit(await api('films/'+film.id+'/audit', { revision:board.revision, ai:use })))}>
      {use ? 'Mit KI prüfen' : 'Lokal prüfen'}</button>)}</div>
    {ai && <small>Die KI-Prüfung sendet aktuelle Projekttexte und den Plan an OpenAI. Es können Kosten entstehen.</small>}
    {audit && <strong>{audit.ai ? 'KI und Regeln' : 'Lokale Regeln'} · {audit.issues.length} Hinweise</strong>}
    {audit?.issues.map((item,i) => <article key={i}>
      <strong>{item.kind} · {shots(board).find(q => q.id === item.quest)?.title || 'Film'}</strong>
      <p>{item.note}</p>{item.sources.map(j => <small key={j}>{audit.sources[j]}</small>)}
    </article>)}
    {children}
    {editor('acts',0,{ title:'Neuer Akt', purpose:'', scenes:[] })}
  </section>;
}

export function QuestLog(props) {
  const {film, idea, ideas, media, setPage, setFocus, run, editor, setEdit, accept, variant} = props;
  const {board, timing, decision, analysis} = film;
  const list = shots(board);
  const [editing, setEditing] = useState(false);
  const [preview, show] = useState(null);
  const [evidence, setEvidence] = useState(false);
  const takes = q => media.takes.filter(t => t.quest_id === q.id).length;
  const pending = list.filter(q => q.status === 'open');
  const next = pending.find(q => q.priority === 'critical' && !takes(q)) ||
    pending.find(q => q.priority === 'normal' && !takes(q)) || pending[0];
  const percent = Math.round(count(list)*100 / (total(list) || 1));
  const cover = [idea, ...ideas.filter(i => film.projects.includes(i.id))].find(i => i.cover_selected && film.projects.includes(i.id));
  const sources = film.sources || analysis.sources;
  const legacy = !decision.questions && board.target > timing.seconds * 1.15;
  const questions = decision.questions || [];
  const inspect = q => film.id ? setFocus(props.active === q ? null : q.id) : show(q);

  return <>
    <header className="mission" style={cover ? { backgroundImage:'linear-gradient(90deg,#141519f7,#15161999),url('+covers[cover.cover].image+')' } : {}}>
      <div><strong><Film size={15}/> {film.id ? 'Questlog' : 'Entwurf'} · {film.ai || analysis.ai ? (decision.version?.startsWith('2.') ? 'KI-Regie' : 'KI-gestützte Vorlage') : 'Lokale Vorlage'}</strong>
        <h2>{board.title}</h2>
        <p>{board.acts.length} Akte · {list.length} Quests · {duration(timing.seconds)}</p>
        <small>{board.target !== timing.seconds && 'Ziel ' + duration(board.target) + ' · '}{sources.length} Textquellen</small>
      </div>
      <div className="gauge" style={{'--turn':percent+'%'}}><span>{percent}%<small>{count(list)} / {total(list)} fertig</small></span></div>
    </header>
    {film.id && <div className="log-tools">
      <button onClick={() => { setFocus(null); setPage('media'); }}><Video size={17}/>Material · {media.assets.length}</button>
      <button aria-pressed={editing} onClick={() => setEditing(!editing)}><Settings2 size={17}/>{editing ? 'Zurück zum Dreh' : 'Film bearbeiten'}</button>
    </div>}
    {editing && <Settings key={board.revision} {...props}/>}
    {(legacy || (!film.id && !!questions.length)) && !editing && <aside className="story-note">
      <strong>{legacy ? 'Dein Film hat noch Platz für mehr' : 'Ergänze deine Geschichte'}</strong>
      {sources.length === 1 && <p>Bisher liegt nur eine Textquelle vor.</p>}
      {questions.slice(0,2).map(q => <p key={q}>{q}</p>)}
      <button onClick={variant}>{film.id ? 'Neue Fassung planen' : 'Schritte ergänzen'}</button>
    </aside>}
    {!film.id && <>
      <div className="film-row"><button className="primary" onClick={accept}>Film anlegen <ArrowRight size={17}/></button>
        <button onClick={() => setEvidence(!evidence)}>Grundlage prüfen</button></div>
      {evidence && <article>
        {analysis.findings.map(f => <p key={f.source}>{sources[f.source]} · {({past:'Rückschau',planned:'Geplant',unclear:'Zeitpunkt offen'})[f.state]}</p>)}
        {[...analysis.assumptions,...analysis.unknown,...timing.warnings].map((x,i) => <small key={i}>{x}</small>)}
      </article>}
    </>}
    {film.id && next && !editing && <button className="next-up" onClick={() => setFocus(next.id)}>
      <Focus/><span><small>{next.priority === 'critical' ? 'Jetzt sichern · zeitkritisch' : 'Nächste Aufnahme'}</small>{next.title}</span><ArrowRight/>
    </button>}
    {film.id && !pending.length && list.length > 0 && <strong><Flag size={17}/> Alle offenen Quests abgeschlossen!</strong>}
    {board.acts.map((a,i) => {
      const items = a.scenes.flatMap(s => s.quests);
      const times = timing.scenes[i];
      const urgent = items.filter(q => q.priority === 'critical' && q.status === 'open');
      const old = {Start:'Einstieg und Ziel', Beobachten:'Dein Vorhaben im Bild', Bilanz:'Ergebnis und Rückblick'};
      return <details className="chapter" key={a.id || i} open={i === 0 || editing || undefined} style={{'--chapter':colors[i%4]}}>
        <summary>
          <span className="chapter-number">{String(i+1).padStart(2,'0')}</span>
          <span><b>{old[a.title] || a.title}</b><small>{count(items)} / {total(items)} fertig · {duration(times.reduce((x,y) => x+y,0))}
            {urgent.length > 0 && <em> · {urgent.length} zeitkritisch</em>}</small></span><ChevronDown size={19}/>
        </summary>
        {editing && <div className="film-row">{editor('acts',0,a)}{editor('scenes',a.id,{ title:'Neue Szene',quests:[] })}</div>}
        {a.scenes.map((s,j) => <section key={s.id || j}>
          {editing && <div className="film-row"><h3>{s.title} · {duration(times[j])}</h3>{editor('scenes',a.id,s)}</div>}
          {s.quests.map((q,k) => {
            const Icon = q.status === 'done' ? Check : q.status === 'skipped' ? SkipForward :
              q.priority === 'critical' ? Zap : q.interval_days ? Repeat2 : CircleDashed;
            const suffix = ' · ' + board.title;
            const title = q.title.endsWith(suffix) ? q.title.slice(0,-suffix.length) : q.title;
            return <React.Fragment key={q.id || k}><button className={'quest-line quest-item '+q.status+' '+q.priority} id={q.id ? 'quest-'+q.id : undefined} aria-expanded={props.active === q || preview === q}
              onClick={() => inspect(q)}>
              <Icon size={20}/><span><b>{title}</b>
                <small><Layers size={13}/>{q.guidance.framing.split(/[.:·]/)[0]} <Clock3 size={13}/>{range(q.raw_seconds)}
                  {q.interval_days > 0 && ' · alle '+q.interval_days+' Tage'}{takes(q)>0 && ' · '+takes(q)+' Takes'}</small>
                {q.priority === 'critical' && q.status === 'open' && <em>Zeitkritisch · Moment sichern</em>}
              </span><span className="quest-state">{q.priority === 'optional' && q.status === 'open' ? 'Optional' : states[q.status]}</span><ChevronRight size={15}/>
            </button>{props.active === q && props.detail}</React.Fragment>;
          })}
          {film.id && editing && <button className="quiet" onClick={() => run(async () => {
            const {quest} = await api('films/'+film.id+'/suggest', { title:'Neue Quest', scene:s.id, ai:false });
            setEdit({ kind:'quests', parent:s.id, item:quest });
          })}><Plus size={16}/>Quest hinzufügen</button>}
        </section>)}
      </details>;
    })}
    {preview && <Dialog title={preview.title} onClose={() => show(null)}>
      <ShotGuide quest={preview}/>
    </Dialog>}
  </>;
}
