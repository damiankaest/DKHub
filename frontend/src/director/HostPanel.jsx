import React from 'react';
import { Notice } from './Notice';

// Docker and DKHub's own start on this server. `host` comes from /api/director/host.
export function HostPanel({ host, starting, stuck, locked, disabled, onStartDocker, onRepairDocker, onAutostart }) {
  if (!host) return null;
  const off = locked || disabled;
  const docker = starting ? 'starting' : host.docker;
  const autostart = host.autostart || {};
  return <section className="service-box host-panel" aria-labelledby="host-title">
    <h2 id="host-title">Server</h2>
    {docker === 'running' && <p className="host-ok">Docker läuft.</p>}
    {docker === 'starting' && <Notice type="busy">Docker startet. Das dauert meist ein bis zwei Minuten, die Liste lädt danach von selbst.</Notice>}
    {docker === 'stopped' && <div className="service-notice error" role="alert"><div>
      <strong>Docker läuft nicht. Deine Dienste sind deshalb nicht erreichbar.</strong>
      {host.docker_can_start
        ? <div className="service-actions">
            <button type="button" className="button primary" disabled={off} onClick={onStartDocker}>Docker starten</button>
            {stuck && host.platform === 'windows' && <button type="button" className="button secondary" disabled={off} onClick={onRepairDocker}>Docker reparieren und neu starten</button>}
          </div>
        : <p>Starte Docker auf dem Server von Hand{host.platform === 'linux' ? ': sudo systemctl start docker' : ' (Docker Desktop öffnen)'}.</p>}
    </div></div>}
    {docker === 'missing' && <div className="service-notice error" role="alert"><div>
      <strong>Docker ist auf dem Server nicht installiert.</strong>
      <p>Starte DKHub einmal von Hand mit {host.platform === 'linux' ? './start.sh' : 'start.ps1'}: das Skript installiert Docker. Danach einmal ab- und wieder anmelden.</p>
    </div></div>}
    {autostart.supported
      ? <label className="check-line"><input type="checkbox" checked={Boolean(autostart.enabled)} disabled={off} onChange={event => onAutostart(event.target.checked)} />
          DKHub nach der Anmeldung automatisch starten (startet auch Docker)</label>
      : <p>Automatischer Start: {autostart.enabled ? 'eingerichtet' : 'nicht eingerichtet'}. {autostart.how}</p>}
  </section>;
}
