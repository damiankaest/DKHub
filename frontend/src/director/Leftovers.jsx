import React, { useState } from 'react';
import { Notice } from './Notice';

// Data and containers without a service: kept by an uninstall or left behind by an interrupted change.
export function Leftovers({ entries, disabled, onRestore, onDelete }) {
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  if (!entries?.length) return null;

  async function run(id, action) {
    setBusy(id); setError('');
    try { await action(); }
    catch (err) { setError(err.message || 'Das hat nicht geklappt.'); }
    finally { setBusy(''); }
  }

  return <section className="service-box leftovers" aria-labelledby="leftovers-title">
    <h2 id="leftovers-title">Zurückgelassene Daten</h2>
    <p>Daten oder alte Container ohne laufenden Dienst. Ein alter Container entsteht, wenn eine Änderung unterbrochen wurde oder die App Daten außerhalb ihrer Volumes hatte.</p>
    <ul className="storage-backups">{entries.map(entry => <li key={entry.service_id}>
      <div>
        <strong>{entry.name}</strong>
        <small>{[entry.volumes.length && `${entry.volumes.length} ${entry.volumes.length === 1 ? 'Volume' : 'Volumes'}`,
          entry.containers.length && `${entry.containers.length} alter Container`].filter(Boolean).join(' · ')}</small>
      </div>
      <div className="service-actions">
        {entry.containers.length > 0 && <button type="button" className="button secondary" disabled={disabled || Boolean(busy)}
          onClick={() => run(entry.service_id, () => onRestore(entry))}>Als Dienst zurückholen</button>}
        <button type="button" className="button danger-quiet" disabled={disabled || Boolean(busy)} onClick={() => {
          if (window.confirm(`Daten von „${entry.name}“ endgültig löschen? Das lässt sich nur mit einem Backup rückgängig machen.`)) run(entry.service_id, () => onDelete(entry));
        }}>{busy === entry.service_id ? 'Einen Moment …' : 'Endgültig löschen'}</button>
      </div>
    </li>)}</ul>
    {error && <Notice type="error">{error}</Notice>}
  </section>;
}
