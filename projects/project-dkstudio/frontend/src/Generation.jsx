import React from 'react';
import { Clapperboard } from 'lucide-react';

const phases = {
  queued:'Auftrag wartet auf die KI',
  analysis:'Projekt wird analysiert',
  story:'Dramaturgie wird entwickelt',
  quests:'Aufnahme-Quests werden geplant',
  review:'Storyboard wird redaktionell geprüft',
  revision:'Änderungen werden eingearbeitet',
  camera:'Kameraanweisungen werden ausgearbeitet',
  validate:'Aufnahmen und Filmlänge werden geprüft',
  saving:'Questlog wird gespeichert',
  done:'Dein Questlog ist fertig',
};

export function Generation({ job, ai, resume, show }) {
  const running = ['queued','running'].includes(job.state);
  const number = Object.keys(phases).indexOf(job.phase);
  return <article className="generation" aria-label="Regieauftrag">
    <strong><Clapperboard size={17}/> {job.title}</strong>
    <h3 aria-live="polite">{phases[job.phase]}</h3>
    {running && <>
      <progress aria-label="Abgeschlossene Phasen" value={number} max={Object.keys(phases).length-1}/>
      {job.phase === 'camera' && <p>{job.completed} von {job.total} Kameraanweisungen fertig</p>}
      <p>{ai ? 'Die Regie läuft auf dem Server weiter. Du kannst diese Seite schließen.' : 'Der Auftrag wartet auf die KI-Konfiguration.'}</p>
    </>}
    {job.state === 'failed' && <><p role="alert">{job.error}</p>
      <button disabled={!ai} onClick={resume}>Generierung fortsetzen</button></>}
    {job.state === 'done' && show && <button className="primary" onClick={show}>Questlog öffnen</button>}
    <small>{Math.floor(job.seconds/60)} min {job.seconds%60} s · {job.calls} KI-Aufrufe · {job.input_tokens} Eingabe- und {job.output_tokens} Ausgabetokens
      {job.calls > job.measured && ' (unvollständig)'}
      {job.cost_usd != null && ' · ca. '+job.cost_usd.toFixed(3)+' USD'}</small>
  </article>;
}
