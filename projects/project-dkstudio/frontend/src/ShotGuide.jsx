import React from 'react';
import { Camera, Clock3, Sun, AudioLines, Scissors } from 'lucide-react';
import { priorities } from './FilmEditor';

export function range(seconds) {
  const scale = seconds < 90 ? 1 : 60;
  const step = scale === 60 ? (seconds < 300 ? 0.5 : 1) : seconds < 15 ? 1 : 5;
  const lower = Math.max(step, Math.floor(seconds * .8 / scale / step) * step);
  const upper = Math.ceil(seconds * 1.2 / scale / step) * step;
  return (lower + '–' + upper).replaceAll('.', ',') + (scale === 60 ? ' min' : ' s');
}

export function ShotGuide({ quest }) {
  const g = quest.guidance;
  return <section className="shot-guide">
    <strong className={quest.priority}>{priorities[quest.priority]} · {g.timing ||
      (quest.priority === 'critical' ? 'Vor der Veränderung aufnehmen.' : 'Wenn das Motiv verfügbar ist.')}</strong>
    <h3>{g.task}</h3>
    <div className="shot-clock">
      <span><Clock3 size={17}/>Aufnehmen <b>{range(quest.raw_seconds)}</b></span>
      <span><Scissors size={17}/>Im Film {quest.overlay && '(parallel)'} <b>{range(quest.cut_seconds)}</b></span>
    </div>
    <article>
      <h3><Camera size={19}/> Kamera einrichten</h3>
      <dl>{[['Ausschnitt',g.framing],['Dein Standort',g.position],['Höhe',g.height],['Blickwinkel',g.angle],
        ['Bewegung',g.motion],['Bildaufbau',g.composition],['Modus',g.mode]].map(([label,value]) =>
          <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    </article>
    <div className="film-grid">
      <article><h3><Sun size={18}/> Licht</h3>{g.light}</article>
      <article><h3><AudioLines size={18}/> Ton</h3>{g.sound}</article>
    </div>
    <div><h3>Warum dieses Bild?</h3><p>{g.reason || g.function}</p></div>
    {g.reference && <p>{g.reference}</p>}
  </section>;
}
