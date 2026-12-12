import React, { useState } from 'react';
import { Icon } from '../Icon';

async function call(path, password, body) {
  const response = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-DKHub-Admin': password }, body: body && JSON.stringify(body) });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Das hat nicht geklappt.');
  return data;
}

// Password, privacy notice and what the assistant should know about the person.
export function AppsAccess({ password, setPassword }) {
  const [expanded, setExpanded] = useState(true);
  const [profile, setProfile] = useState(null);
  const [apps, setApps] = useState([]);
  const [note, setNote] = useState('');

  async function act(action) {
    setNote('');
    try { await action(); } catch (err) { setNote(err.message); }
  }
  return <details className="assistant-access" open={expanded} onToggle={event => { if (event.target === event.currentTarget) setExpanded(event.currentTarget.open); }}>
    <summary><Icon name="key" size={16} />Zugang zu deinen Apps <small>{password ? 'Eingegeben' : 'Admin-Passwort erforderlich'}</small></summary>
    <label>Admin-Passwort<input type="password" autoComplete="current-password" placeholder="Passwort für App-Daten" value={password} onChange={event => { setPassword(event.target.value); setProfile(null); setNote(''); }} /></label>
    <p>Deine Nachricht, dein Profil und die gelesenen App-Daten gehen an OpenAI. Es können Kosten entstehen. Der Assistent liest nur, er ändert nichts.</p>
    {profile === null
      ? <button type="button" className="button secondary" disabled={!password} onClick={() => act(async () => { const data = await call('/api/assistant/profile/read', password); setProfile(data.text); setApps(data.apps); })}>Über mich bearbeiten</button>
      : <>
        <p>{apps.length ? `Verbunden: ${apps.join(', ')}` : 'Noch keine App verbunden. Das geht unter Dienste auf der Karte einer App.'}</p>
        <label>Das soll der Assistent über dich wissen<textarea rows="4" maxLength={2000} placeholder="z. B. Ziele, Equipment, Trainingstage, Verletzungen" value={profile} onChange={event => setProfile(event.target.value)} /></label>
        <button type="button" className="button secondary" onClick={() => act(async () => { await call('/api/assistant/profile', password, { text: profile }); setNote('Gespeichert.'); })}>Speichern</button>
      </>}
    {note && <p role="status">{note}</p>}
  </details>;
}
