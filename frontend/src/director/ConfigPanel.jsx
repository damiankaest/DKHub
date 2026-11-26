import React, { useEffect, useState } from 'react';
import { Icon } from '../Icon';
import { EnvFields } from './EnvFields';
import { defaultEnv } from './defaultEnv';
import { Notice } from './Notice';

// Values of secrets never reach the browser; an untouched field keeps the stored one.
function toRows(env) {
  const rows = env.map((entry, id) => ({ id, key: entry.key, value: entry.value ?? '', secret: entry.secret, stored: entry.value === null,
    placeholder: entry.value === null ? 'unverändert' : undefined, label: entry.key }));
  return [...rows, ...defaultEnv().filter(item => !rows.some(row => row.key === item.key))];
}

function changes(rows) {
  const seen = new Set();
  return rows.filter(row => row.key.trim() || row.value).flatMap(row => {
    const key = row.key.trim();
    if (!/^[A-Za-z_][A-Za-z0-9_]{0,127}$/.test(key)) throw new Error('Variablennamen bestehen aus Buchstaben, Ziffern und Unterstrichen und beginnen nicht mit einer Ziffer.');
    if (seen.has(key)) throw new Error(`Die Einstellung ${key} steht doppelt in der Liste.`);
    seen.add(key);
    if (row.stored && !row.value) return [{ key, value: null }];
    return [{ key, value: row.value }];
  });
}

export function ConfigPanel({ service, locked, disabled, load, save, onSaved }) {
  const [open, setOpen] = useState(false);
  const [config, setConfig] = useState(null);
  const [rows, setRows] = useState([]);
  const [accepted, setAccepted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  async function refresh() {
    setError('');
    try {
      const result = await load(service.id);
      setConfig(result); setRows(toRows(result.env)); setAccepted(false);
    } catch (err) { setError(err.message || 'Die Einstellungen konnten nicht geladen werden.'); }
  }
  useEffect(() => { if (open && !locked) refresh(); }, [open, locked]);

  async function submit(event) {
    event.preventDefault();
    setError(''); setMessage(''); setBusy(true);
    try {
      const result = await save(service.id, { env: changes(rows), accept_data_loss: accepted });
      setMessage(result.previous
        ? `Gespeichert. Der Dienst läuft mit den neuen Einstellungen. Der alte Container mit seinen Daten heißt ${result.previous} und bleibt gestoppt erhalten.`
        : 'Gespeichert. Der Dienst läuft mit den neuen Einstellungen.');
      await onSaved(result);
      await refresh();
    } catch (err) { setError(err.message || 'Speichern fehlgeschlagen.'); }
    finally { setBusy(false); }
  }

  const risky = config?.data.length > 0;
  return <details className="service-more service-config" onToggle={event => { if (event.target === event.currentTarget) setOpen(event.currentTarget.open); }}>
    <summary>Einstellungen ändern<Icon name="down" size={15} /></summary>
    {locked && <p>Gib oben zuerst das Admin-Passwort ein.</p>}
    {config && !config.editable && <p>{config.reason}</p>}
    {config?.editable && <form onSubmit={submit}>
      <EnvFields rows={rows} onChange={next => { setRows(next); setMessage(''); }} suggestions={config.suggestions} disabled={busy} open />
      <p>Beim Speichern wird der Dienst kurz beendet und mit den neuen Werten neu erstellt. Adresse und Volumes bleiben.</p>
      {risky && <div className="service-notice error" role="alert"><div>
        <strong>Diese App hat Daten außerhalb eines Volumes gespeichert.</strong>
        <p>Der neue Container startet ohne sie. Der alte wird gestoppt aufbewahrt. Sichere deine Daten am besten vorher in der App.</p>
        <p>{config.data.slice(0, 6).join(', ')}{config.data.length > 6 ? ' …' : ''}</p>
        <label className="check-line"><input type="checkbox" checked={accepted} onChange={event => setAccepted(event.target.checked)} />Ich habe verstanden, dass die App neu beginnt.</label>
      </div></div>}
      <button className="button primary" disabled={busy || disabled || locked || (risky && !accepted)}>{busy ? 'Wird neu gestartet …' : 'Speichern und neu starten'}</button>
    </form>}
    {message && <Notice type="success">{message}</Notice>}
    {error && <Notice type="error">{error}</Notice>}
  </details>;
}
