import React, { useEffect, useState } from 'react';
import { Icon } from '../Icon';
import { Notice } from './Notice';

// Shown only for apps that offer MCP (or say it is switched off).
export function McpPanel({ service, locked, adminCall, privateCall }) {
  const [probe, setProbe] = useState(null);
  const [password, setPassword] = useState('');
  const [token, setToken] = useState('');
  const [tools, setTools] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  useEffect(() => {
    if (locked || service.state !== 'running') return;
    let current = true;
    adminCall(`/api/mcp/${service.id}/probe`).then(result => { if (current) setProbe(result); }, () => {});
    return () => { current = false; };
  }, [service.id, service.state, locked]);

  if (!probe || (!probe.connected && !['available', 'disabled'].includes(probe.state))) return null;

  async function act(action, text) {
    setBusy(true); setError(''); setMessage('');
    try {
      const result = await privateCall(`/api/mcp/${service.id}/${action}`, password, action === 'connect' ? { token: token.trim() } : undefined);
      setTools(result.tools); setProbe(old => ({ ...old, connected: result.connected })); setToken(''); setMessage(text);
    } catch (err) { setError(err.message || 'Das hat nicht geklappt.'); }
    finally { setBusy(false); }
  }
  const reading = tools?.filter(tool => tool.readOnly) || [];
  const writing = tools?.filter(tool => !tool.readOnly) || [];

  return <details className="service-more service-mcp">
    <summary>Assistent (MCP){probe.connected && <span className="official">Verbunden</span>}<Icon name="down" size={15} /></summary>
    {probe.state === 'disabled' && !probe.connected ? <p>Diese App kann MCP, es ist aber ausgeschaltet. Setze unter „Einstellungen ändern“ MCP_ENABLED auf 1.</p> : <>
      <p>Mit einem Token der App soll der Assistent künftig ihre Daten lesen können. Im Moment ist das im Chat noch nicht möglich; der Zugang wird nur gespeichert. Der Assistent trägt nichts ein und löscht nichts.</p>
      <form onSubmit={event => { event.preventDefault(); act('connect', 'Verbunden und gespeichert. Der Chat kann diese Daten noch nicht lesen.'); }}>
        <label className="director-label">Admin-Passwort für App-Daten<input type="password" autoComplete="current-password" value={password} onChange={event => setPassword(event.target.value)} /></label>
        <label className="director-label">{probe.connected ? 'Neuer MCP-Token' : 'MCP-Token'}<input type="password" autoComplete="off" spellCheck={false} placeholder="aus der App, z. B. Settings → API Tokens" value={token} onChange={event => setToken(event.target.value)} /><small>Ein Token mit Leserecht (mcp:read) genügt.</small></label>
        <div className="service-actions">
          <button className="button primary" disabled={busy || !password || token.trim().length < 8}>{busy ? 'Einen Moment …' : 'Verbinden und prüfen'}</button>
          {probe.connected && <button type="button" className="button secondary" disabled={busy || !password} onClick={() => act('status', '')}>Werkzeuge anzeigen</button>}
          {probe.connected && <button type="button" className="button danger-quiet" disabled={busy || !password} onClick={() => act('disconnect', 'Verbindung getrennt, der Token wurde gelöscht.')}>Trennen</button>}
        </div>
      </form>
    </>}
    {reading.length > 0 && <p>Der Assistent darf lesen: {reading.map(tool => tool.name).join(', ')}</p>}
    {writing.length > 0 && <p>Noch nicht genutzt (schreibt oder löscht): {writing.map(tool => tool.name).join(', ')}</p>}
    {message && <Notice type="success">{message}</Notice>}
    {error && <Notice type="error">{error}</Notice>}
  </details>;
}
