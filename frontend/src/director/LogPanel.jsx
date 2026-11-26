import React, { useEffect, useRef, useState } from 'react';
import { Icon } from '../Icon';

const PROBLEM = /error|warn|fail|fatal|panic|denied|invalid|unauthori|forbidden|→ [45]\d\d|\b[45]\d\d\b/i;

// Docker prefixes a UTC time; show it as local time.
function readable(line) {
  const match = /^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d+)?Z (.*)$/.exec(line);
  return match ? `${new Date(match[1] + 'Z').toLocaleTimeString('de-DE')}  ${match[2]}` : line;
}

// What the app itself reports, loaded only while the section is open.
export function LogPanel({ service, locked, load }) {
  const [open, setOpen] = useState(false);
  const [lines, setLines] = useState(null);
  const [error, setError] = useState('');
  const [live, setLive] = useState(false);
  const [problems, setProblems] = useState(false);
  const [copied, setCopied] = useState('');
  const output = useRef(null);
  const pending = useRef(false);

  async function refresh() {
    if (pending.current || locked) return;
    pending.current = true;
    try { setLines((await load(service.id)).lines); setError(''); }
    catch (err) { setError(err.message || 'Das Protokoll konnte nicht geladen werden.'); }
    finally { pending.current = false; }
  }
  useEffect(() => { if (open) refresh(); }, [open, locked]);
  useEffect(() => {
    if (!open || !live) return;
    const timer = setInterval(() => { if (!document.hidden) refresh(); }, 3000);
    return () => clearInterval(timer);
  }, [open, live, locked]);

  const shown = (lines || []).filter(line => !problems || PROBLEM.test(line)).map(readable);
  // Newest entries are at the end.
  useEffect(() => { if (output.current) output.current.scrollTop = output.current.scrollHeight; }, [lines, problems]);

  async function copy() {
    const text = shown.join('\n');
    try { await navigator.clipboard.writeText(text); setCopied('Kopiert.'); }
    catch {
      // The clipboard API needs https; selecting the text still allows Ctrl+C.
      window.getSelection().selectAllChildren(output.current);
      setCopied('Text ist markiert, kopiere ihn mit Strg+C.');
    }
  }

  return <details className="service-more service-log" onToggle={event => { if (event.target === event.currentTarget) setOpen(event.currentTarget.open); }}>
    <summary>Protokoll<Icon name="down" size={15} /></summary>
    <p>Die letzten Meldungen der App. Passwörter und Schlüssel werden soweit erkennbar verdeckt; prüfe den Text trotzdem, bevor du ihn weitergibst.</p>
    {locked && <p>Gib oben zuerst das Admin-Passwort ein.</p>}
    <div className="service-actions">
      <button type="button" className="button secondary" disabled={locked} onClick={refresh}>Neu laden</button>
      <button type="button" className="button secondary" disabled={!shown.length} onClick={copy}>Kopieren</button>
    </div>
    <label className="check-line"><input type="checkbox" checked={live} onChange={event => setLive(event.target.checked)} />Laufend aktualisieren</label>
    <label className="check-line"><input type="checkbox" checked={problems} onChange={event => setProblems(event.target.checked)} />Nur Warnungen und Fehler</label>
    {copied && <p role="status">{copied}</p>}
    {error && <p className="form-error" role="alert">{error}</p>}
    {lines && <pre ref={output} tabIndex={0} aria-label={`Protokoll von ${service.name}`}>{shown.length ? shown.join('\n') : problems ? 'Keine Warnungen oder Fehler in den letzten Meldungen.' : 'Die App hat noch nichts gemeldet.'}</pre>}
  </details>;
}
