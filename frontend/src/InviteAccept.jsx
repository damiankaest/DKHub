import React, { useEffect, useState } from 'react';
import { accountRequest, signIn } from './session';

// Opened with /?einladung=<token>: the invited person picks a name and a password.
export function InviteAccept({ token, onDone }) {
  const [invite, setInvite] = useState(null);
  const [error, setError] = useState('');
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    accountRequest(`/api/accounts/invites/${encodeURIComponent(token)}`, undefined, 'GET').then(setInvite, err => setError(err.message));
  }, [token]);

  async function submit(event) {
    event.preventDefault();
    setBusy(true); setError('');
    try { await signIn(`/api/accounts/invites/${encodeURIComponent(token)}/accept`, { name, password }); onDone(); }
    catch (err) { setError(err.message); setBusy(false); }
  }

  return <section className="settings-panel panel login-panel invite-accept" aria-labelledby="invite-title">
    <div className="panel-title"><div><span className="kicker">EINLADUNG</span><h1 id="invite-title">Willkommen bei DKHub</h1></div></div>
    {invite ? <form className="add-form" onSubmit={submit}>
      <p>Du wurdest als {invite.role === 'admin' ? 'Admin' : 'Mitglied'} eingeladen. Wähle deinen Namen und ein Passwort.</p>
      <label>Dein Name<input value={name} onChange={e => setName(e.target.value)} required maxLength={40} autoComplete="username" /></label>
      <label>Passwort (mindestens 8 Zeichen)<input type="password" value={password} onChange={e => setPassword(e.target.value)} required minLength={8} autoComplete="new-password" /></label>
      <button className="button primary" disabled={busy}>{busy ? 'Einen Moment …' : 'Konto anlegen'}</button>
      <p>Tipp: Über „Teilen → Zum Home-Bildschirm“ wird DKHub auf dem Handy zur App.</p>
    </form> : !error && <p>Einladung wird geprüft …</p>}
    {error && <><p className="feedback error" role="alert">{error}</p>
      <button type="button" className="button secondary" onClick={onDone}>Zur Bibliothek</button></>}
  </section>;
}
