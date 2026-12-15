import { useEffect, useState } from 'react';
import { Lightbulb, Orbit, Gem } from 'lucide-react';
import atelier from './images/atelier.webp';
import coast from './images/coast.webp';
import neon from './images/neon.webp';
import forest from './images/forest.webp';
import sound from './images/sound.webp';
import dunes from './images/dunes.webp';

export const covers = [
  { image: atelier, name: 'Werkstatt' },
  { image: coast, name: 'Küste' },
  { image: neon, name: 'Neonlicht' },
  { image: forest, name: 'Wald' },
  { image: sound, name: 'Tonstudio' },
  { image: dunes, name: 'Dünen' },
];

export const stages = {
  spark: { name: 'Ideenfunke', Icon: Lightbulb },
  developing: { name: 'In Entwicklung', Icon: Orbit },
  concept: { name: 'Konzept', Icon: Gem },
};

const date = new Intl.DateTimeFormat('de-DE', { day: 'numeric', month: 'short', year: 'numeric' });
export const formatDate = value => date.format(new Date(value));
export const libraryUrl = archived => archived ? '#/archiv' : '#/ideen';
export const ideaUrl = id => `#/ideen/${id}`;

async function request(method, id, body, signal) {
  const url = id == null ? '/api/ideas' : `/api/ideas/${id}`;
  let response;
  try {
    response = await fetch(url, {
      method, signal,
      headers: body && { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error('Keine Verbindung zum Studio. Prüfe deine Verbindung und versuche es erneut.');
  }
  if ([409, 413, 429, 502, 503, 504].includes(response.status)) {
    const body = await response.json().catch(() => null);
    const message = typeof body?.detail === 'string' ? body.detail : 'Das Studio ist gerade nicht erreichbar.';
    throw Object.assign(new Error(message), { status: response.status });
  }
  if (response.status === 404) throw new Error('Diese Idee existiert nicht mehr.');
  if (response.status === 422) throw new Error('Bitte prüfe die Eingaben und ihre Länge.');
  if (!response.ok) throw new Error('Das Studio ist gerade nicht erreichbar. Bitte versuche es erneut.');
  return response.status === 204 ? null : response.json();
}

export const createIdea = fields => request('POST', null, fields);
export const changeIdea = (id, fields) => request('PATCH', id, fields);
export const removeIdea = id => request('DELETE', id);
export const loadWorkshop = id => request('GET', `${id}/workshop`);
export const contribute = (work, path, command = {}, method = 'POST') => request(method, `${work.idea.id}/entries${path}`, {
  revision: work.revision, ...command,
});

export function useIdeas(id) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    request('GET', id, undefined, controller.signal).then(result => {
      if (!controller.signal.aborted) setData(result);
    }).catch(err => {
      if (!controller.signal.aborted) setError(err.message);
    });
    return () => controller.abort();
  }, [id, attempt]);

  function retry() {
    setError('');
    setAttempt(value => value + 1);
  }
  return { data, setData, error, retry };
}
