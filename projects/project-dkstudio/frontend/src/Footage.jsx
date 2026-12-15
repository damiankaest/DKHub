import React, { useState } from 'react';
import { UploadCloud, Download } from 'lucide-react';
import { sha256 } from '@noble/hashes/sha2.js';
import { bytesToHex } from '@noble/hashes/utils.js';

export async function api(path, body, method = body ? 'POST' : 'GET') {
  const block = body instanceof Blob;
  const response = await fetch('/api/' + path, {
    method, headers: body && !block ? { 'Content-Type': 'application/json' } : {},
    body: block ? body : JSON.stringify(body),
  });
  const result = await response.json().catch(() => null);
  if (!response.ok) throw Object.assign(new Error(typeof result?.detail === 'string' ? result.detail :
    'Eingaben prüfen. Videos müssen einen lesbaren MOV- oder MP4-Filmkopf haben.'), { status:response.status });
  return result;
}

export const duration = seconds => seconds == null ? 'Dauer unbekannt' :
  Math.floor(seconds / 60) + ':' + String(Math.floor(seconds % 60)).padStart(2, '0') + ' min';
const date = value => new Date(value).toLocaleString('de-DE', { dateStyle: 'medium', timeStyle: 'short' });
const blockSize = 4 * 1024 * 1024;

function TakePlayer({ asset }) {
  const [playing, setPlaying] = useState(false);
  const [failed, setFailed] = useState(false);
  return <div className="take-player">
    <button onClick={() => setPlaying(!playing)}>{playing ? 'Vorschau schließen' : 'Aufnahme ansehen'}</button>
    {playing && <video controls playsInline autoPlay aria-label={asset.name}
      onError={() => setFailed(true)} src={'/api/media/' + asset.id + '/original?play=true'}/>}
    {playing && failed && <p>Vorschau hier nicht möglich. Lade das Original über den Dateinamen herunter.</p>}
  </div>;
}

async function send(job, project, progress) {
  const { file } = job;
  if (!job.digest) {
    const hash = sha256.create();
    for (let start = 0; start < file.size; start += blockSize) {
      progress('Datei prüfen · ' + Math.floor(100 * start / file.size) + ' %');
      hash.update(new Uint8Array(await file.slice(start, start + blockSize).arrayBuffer()));
    }
    job.digest = bytesToHex(hash.digest());
  }
  if (job.expected && job.expected !== job.digest) {
    throw Object.assign(new Error('Der Inhalt stimmt nicht mit dem begonnenen Upload überein.'), { status:422 });
  }
  let state = job.key ? await api('media/' + job.key + '/offset') :
    await api('media', { project, name: file.name, size: file.size, sha256:job.digest });
  job.key = state.id;
  let failures = 0;
  while (!state.ready) {
    progress(file.name + ' · ' + Math.floor(100 * state.received / file.size) + ' %');
    try {
      state = await api('media/' + state.id + '?offset=' + state.received,
        file.slice(state.received, state.received + blockSize), 'PUT');
      failures = 0;
    } catch (error) {
      if (error.status === 422 || ++failures > 3) throw error;
      await new Promise(resolve => setTimeout(resolve, 750 * failures));
      state = await api('media/' + state.id + '/offset').catch(() => state);
    }
  }
  progress(file.name + ' · 100 %');
  return state.id;
}

export function Footage({ project, projects, ideas, media, refresh, run, quest }) {
  const [owner, setOwner] = useState(projects.includes(project) ? project : projects[0]);
  const [progress, setProgress] = useState('');
  const [event, setEvent] = useState('');
  const [when, setWhen] = useState('');
  const [milestone, setMilestone] = useState('');
  const [selected, setSelected] = useState('');
  const [onlyFree, setOnlyFree] = useState(false);
  const [retry, setRetry] = useState(null);
  const { assets, takes } = media;
  const linked = takes.filter(t => t.quest_id === quest?.id);
  const events = [...new Map(linked.map(t => [t.event_id, t])).values()];
  const video = id => assets.find(a => a.id === id);

  async function attach(id, group) {
    const result = await api('media/' + id + '/takes', {
      event: Number(group) || null, quest: quest.id, milestone,
      occurred: when ? new Date(when).toISOString() : null,
    });
    setEvent(String(result.event));
    return result.event;
  }

  function upload(files, batch = Array.from(files, file => ({ file }))) {
    run(async () => {
      setRetry(null);
      let group = event;
      try {
        while (batch.length) {
          const id = await send(batch[0], owner, setProgress);
          batch.shift();
          if (quest) group = await attach(id, group);
        }
      } catch (error) {
        if (error.status === 422) batch.shift();
        if (batch.length) setRetry(batch);
        throw error;
      } finally {
        setProgress('');
        await refresh();
      }
    });
  }

  function original(asset) {
    return <a className="original" href={'/api/media/' + asset.id + '/original'} download>
      <Download size={16}/>{asset.name} · {duration(asset.duration)} · {(asset.bytes / 1048576).toFixed(2)} MiB
    </a>;
  }

  return <section className="reel">
    <h3>{quest ? 'Aufnahmen · ' + linked.length : 'Medien-Inbox · ' + assets.length}</h3>
    {quest && <>
      {events.map(e => <article key={e.event_id}>
        <strong>{date(e.occurred_at)} · {e.milestone || 'Drehtermin'}</strong>
        {linked.filter(t => t.event_id === e.event_id).map(t => <div className="film-row" key={t.media_id}>
          {original(video(t.media_id))}
          <TakePlayer asset={video(t.media_id)}/>
          <button onClick={() => run(async () => {
            await api('media/' + t.media_id + '/takes/' + e.event_id, null, 'DELETE');
            setEvent('');
            await refresh();
          })}>Zuordnung lösen</button>
        </div>)}
      </article>)}
      <label>Aufnahmeereignis<select value={event} onChange={e => setEvent(e.target.value)}>
        <option value="">Neuer Drehtermin</option>
        {events.map(e => <option key={e.event_id} value={e.event_id}>Weiterer Take · {date(e.occurred_at)} {e.milestone}</option>)}
      </select></label>
      {!event && <div className="film-grid">
        <label>Aufnahmezeit<input type="datetime-local" value={when} onChange={e => setWhen(e.target.value)}/>
          <small>Leer übernimmt die Filmzeit aus der Datei, ersatzweise jetzt.</small></label>
        <label>Meilenstein oder Kameranotiz<input value={milestone} maxLength={200} onChange={e => setMilestone(e.target.value)}/></label>
      </div>}
      {assets.length > 0 && <div className="film-row">
        <select aria-label="Vorhandenes Video" value={selected} onChange={e => setSelected(e.target.value)}>
          <option value="">Aus Medien-Inbox wählen</option>
          {assets.filter(a => projects.includes(a.idea_id)).map(a => <option key={a.id} value={a.id}>{a.name} · {date(a.recorded_at || a.created_at)}</option>)}
        </select>
        <button disabled={!selected} onClick={() => run(async () => {
          await attach(selected, event);
          setSelected('');
          await refresh();
        })}>Zuordnen</button>
      </div>}
    </>}
    {projects.length > 1 && <label>Neue Originale speichern bei<select value={owner} onChange={e => setOwner(Number(e.target.value))}>
      {projects.map(id => <option key={id} value={id}>{ideas.find(i => i.id === id)?.title}</option>)}
    </select></label>}
    {media.storage_error ? <p role="alert">Upload deaktiviert. {media.storage_error}</p> :
    <label className="drop" onDragOver={e => e.preventDefault()} onDrop={e => {
      e.preventDefault();
      if (!e.currentTarget.querySelector('input').matches(':disabled')) upload(e.dataTransfer.files);
    }}>
      <UploadCloud/> Videos wählen oder hier ablegen
      <small>MP4 oder MOV · mehrere Dateien {quest && 'als Takes eines Termins'}</small>
      <input type="file" multiple accept=".mp4,.mov,video/mp4,video/quicktime" onChange={e => {
        upload(e.target.files);
        e.target.value = '';
      }}/>
    </label>}
    {progress && <strong role="status">{progress}</strong>}
    {!media.storage_error && media.pending?.map(p => <article key={p.id}>
      <strong>{p.name} · {Math.floor(100 * p.received / p.bytes)} % übertragen</strong>
      <small>{ideas.find(i => i.id === p.idea_id)?.title} · {quest ? 'Fortsetzung für diese Quest' : 'Fortsetzung in der Inbox'}</small>
      {p.sha256 && <label>Zum Fortsetzen Original erneut auswählen
        <input type="file" accept=".mov,.mp4" onChange={e => {
          const file = e.target.files[0];
          e.target.value = '';
          if (file) upload([], [{ file, key:p.id, expected:p.sha256 }]);
        }}/>
      </label>}
      <button onClick={() => run(async () => {
        if (!confirm('Unvollständigen Upload verwerfen?')) return;
        await api('media/' + p.id + '/partial', null, 'DELETE');
        setRetry(null);
        await refresh();
      })}>Teilupload verwerfen</button>
    </article>)}
    {retry && <button onClick={() => upload([], retry)}>Upload fortsetzen · {retry[0].file.name}</button>}
    {!quest && <>
      <label><input type="checkbox" checked={onlyFree} onChange={e => setOnlyFree(e.target.checked)}/> Nur unzugeordnet</label>
      {assets.map(a => {
        const links = takes.filter(t => t.media_id === a.id);
        if (onlyFree && links.length) return null;
        return <article key={a.id}>
          {original(a)}
          <small>{a.recorded_at ? 'Aufgenommen ' + date(a.recorded_at) : 'Hochgeladen ' + date(a.created_at)} · {a.path}</small>
          {links.map(t => <p key={t.event_id}>{[t.film, t.act, t.scene, t.title].join(' › ')}</p>)}
          {!links.length && <p>Unzugeordnet · Öffne eine Quest, um das Video zu verwenden.</p>}
        </article>;
      })}
    </>}
  </section>;
}
