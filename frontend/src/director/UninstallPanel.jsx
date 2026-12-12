import React, { useState } from 'react';
import { Icon } from '../Icon';
import { Notice } from './Notice';

// Removes the container. Keeping the data is the default; deleting it needs the service name typed in.
export function UninstallPanel({ service, locked, disabled, uninstall, onRemoved }) {
  const [mode, setMode] = useState('keep');
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const volumes = service.volumes?.length || 0;
  const deleting = mode === 'delete';
  const ready = !deleting || name.trim() === service.name;

  async function submit(event) {
    event.preventDefault();
    if (!ready) return;
    setBusy(true); setError('');
    try { await onRemoved(await uninstall(service.id, { data: mode, confirm_name: deleting ? name.trim() : '' })); }
    catch (err) { setError(err.message || 'Der Dienst konnte nicht deinstalliert werden.'); setBusy(false); }
  }

  return <details className="service-more service-uninstall">
    <summary>Deinstallieren<Icon name="down" size={15} /></summary>
    {locked && <p>Gib oben zuerst das Admin-Passwort ein.</p>}
    <form onSubmit={submit}>
      <p>Der Container wird entfernt, die Kachel verschwindet aus der Bibliothek und eine Assistent-Verbindung wird getrennt. Backups bleiben erhalten.</p>
      <fieldset disabled={busy || locked}>
        <legend>Daten des Dienstes</legend>
        <label className="check-line"><input type="radio" name={'uninstall-' + service.id} checked={!deleting} onChange={() => setMode('keep')} />
          Daten behalten ({volumes} {volumes === 1 ? 'Volume' : 'Volumes'}). Sie erscheinen danach unter „Zurückgelassene Daten“ und lassen sich später löschen.</label>
        <label className="check-line"><input type="radio" name={'uninstall-' + service.id} checked={deleting} onChange={() => setMode('delete')} />
          Daten endgültig löschen</label>
      </fieldset>
      {deleting && <div className="service-notice error" role="alert"><div>
        <strong>Volumes und alte Container dieses Dienstes werden gelöscht.</strong>
        <p>Das lässt sich nur mit einem Backup rückgängig machen. Daten außerhalb von Volumes gehen ebenfalls verloren.</p>
        <label className="director-label">Zur Bestätigung „{service.name}“ eingeben<input value={name} onChange={event => setName(event.target.value)} autoComplete="off" spellCheck={false} disabled={busy} /></label>
      </div></div>}
      <button className={'button ' + (deleting ? 'danger' : 'secondary')} disabled={busy || disabled || locked || !ready}>
        {busy ? 'Wird deinstalliert …' : deleting ? 'Deinstallieren und Daten löschen' : 'Deinstallieren, Daten behalten'}</button>
    </form>
    {error && <Notice type="error">{error}</Notice>}
  </details>;
}
