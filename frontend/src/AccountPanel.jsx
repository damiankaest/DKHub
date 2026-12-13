import React, { useEffect, useState } from 'react';
import { Icon } from './Icon';
import { accountRequest, signIn, signOut, useSession } from './session';

const roleName = role => role === 'admin' ? 'Admin' : 'Mitglied';
const dateFormat = new Intl.DateTimeFormat('de-DE', { dateStyle: 'medium' });

function Feedback({ message }) {
  if (!message) return null;
  return <p className={'feedback ' + (message.error ? 'error' : '')} role={message.error ? 'alert' : 'status'}>{message.text}</p>;
}

function useForm() {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  async function run(action, success) {
    setBusy(true); setMessage(null);
    try { await action(); if (success) setMessage({ text: success }); }
    catch (err) { setMessage({ error: true, text: err.message }); }
    finally { setBusy(false); }
  }
  return { busy, message, run, setMessage };
}

function SetupForm() {
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [repeat, setRepeat] = useState('');
  const [adminPassword, setAdminPassword] = useState('');
  const form = useForm();
  return <form className="add-form" onSubmit={event => {
    event.preventDefault();
    if (password !== repeat) { form.setMessage({ error: true, text: 'Die beiden Passwörter sind verschieden.' }); return; }
    form.run(() => signIn('/api/accounts/setup', { name, password, admin_password: adminPassword }));
  }}>
    <div className="section-intro"><h2>Erstes Admin-Konto</h2><p>Lege dein eigenes Konto an. Danach lädst du weitere Personen per Link ein und brauchst das Admin-Passwort aus der .env im Alltag nicht mehr.</p></div>
    <label>Dein Name<input value={name} onChange={e => setName(e.target.value)} required maxLength={40} autoComplete="username" /></label>
    <label>Neues Passwort (mindestens 8 Zeichen)<input type="password" value={password} onChange={e => setPassword(e.target.value)} required minLength={8} autoComplete="new-password" /></label>
    <label>Passwort wiederholen<input type="password" value={repeat} onChange={e => setRepeat(e.target.value)} required minLength={8} autoComplete="new-password" /></label>
    <label>Admin-Passwort aus der .env (zur Bestätigung)<input type="password" value={adminPassword} onChange={e => setAdminPassword(e.target.value)} required autoComplete="off" /></label>
    <button className="button primary" disabled={form.busy}>{form.busy ? 'Wird angelegt …' : 'Konto anlegen'}</button>
    <Feedback message={form.message} />
  </form>;
}

function LoginForm() {
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const form = useForm();
  return <form className="add-form" onSubmit={event => { event.preventDefault(); form.run(() => signIn('/api/accounts/login', { name, password })); }}>
    <div className="section-intro"><h2>Anmelden</h2><p>Noch kein Konto? Lass dir von einem Admin einen Einladungslink schicken.</p></div>
    <label>Name<input value={name} onChange={e => setName(e.target.value)} required maxLength={40} autoComplete="username" /></label>
    <label>Passwort<input type="password" value={password} onChange={e => setPassword(e.target.value)} required autoComplete="current-password" /></label>
    <button className="button primary" disabled={form.busy}>{form.busy ? 'Prüft …' : 'Anmelden'}</button>
    <Feedback message={form.message} />
  </form>;
}

function PasswordForm() {
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const form = useForm();
  return <details className="service-more">
    <summary>Passwort ändern<Icon name="down" size={15} /></summary>
    <form className="add-form" onSubmit={event => {
      event.preventDefault();
      form.run(async () => { await accountRequest('/api/accounts/password', { current, new: next }); setCurrent(''); setNext(''); }, 'Passwort geändert. Andere Geräte melden sich neu an.');
    }}>
      <label>Bisheriges Passwort<input type="password" value={current} onChange={e => setCurrent(e.target.value)} required autoComplete="current-password" /></label>
      <label>Neues Passwort (mindestens 8 Zeichen)<input type="password" value={next} onChange={e => setNext(e.target.value)} required minLength={8} autoComplete="new-password" /></label>
      <button className="button secondary" disabled={form.busy}>Passwort speichern</button>
      <Feedback message={form.message} />
    </form>
  </details>;
}

function InviteLink({ invite, onClose }) {
  // A path, not a query: messengers link a bare address followed by /?x=y only partly.
  const link = `${location.origin}/einladung/${invite.token}`;
  const text = `Du bist zu unserem DKHub eingeladen. Öffne den Link im WLAN zu Hause: ${link}`;
  const [copied, setCopied] = useState('');
  async function copy() {
    try { await navigator.clipboard.writeText(link); setCopied('Link kopiert.'); }
    catch { setCopied('Markiere den Link und kopiere ihn mit Strg+C.'); }
  }
  return <div className="service-notice invite-link" role="status"><div>
    <strong>Einladung als {roleName(invite.role)}, gültig bis {dateFormat.format(new Date(invite.expires * 1000))}</strong>
    <p><code>{link}</code></p>
    <p>Der Link wird nur jetzt angezeigt und funktioniert einmal.</p>
    <div className="service-actions">
      <button type="button" className="button secondary" onClick={copy}>Link kopieren</button>
      {navigator.share && <button type="button" className="button secondary" onClick={() => navigator.share({ title: 'DKHub-Einladung', text, url: link }).catch(() => {})}>Teilen</button>}
      <a className="button secondary" href={`https://wa.me/?text=${encodeURIComponent(text)}`} target="_blank" rel="noopener noreferrer">Per WhatsApp senden</a>
      <button type="button" className="button quiet" onClick={onClose}>Fertig</button>
    </div>
    {copied && <p>{copied}</p>}
  </div></div>;
}

function People({ me }) {
  const [data, setData] = useState(null);
  const [role, setRole] = useState('member');
  const [invite, setInvite] = useState(null);
  const form = useForm();
  const load = () => form.run(async () => setData(await accountRequest('/api/accounts/people', undefined, 'GET')));
  useEffect(() => { load(); }, []);
  const change = (path, body, method = 'POST') => form.run(async () => { await accountRequest(path, body, method); setData(await accountRequest('/api/accounts/people', undefined, 'GET')); });
  return <section className="service-box people" aria-labelledby="people-title">
    <h2 id="people-title">Personen in diesem DKHub</h2>
    <p>Alle sehen die Bibliothek und nutzen die Apps. Admins verwalten zusätzlich Dienste, Schlüssel und Personen. Konten in den einzelnen Apps (z. B. Mealie) legt jede Person dort selbst an.</p>
    {data && <ul className="storage-backups">{data.users.map(user => <li key={user.id}>
      <div><strong>{user.name}</strong>{user.id === me.id && <small> (du)</small>}</div>
      <div className="service-actions">
        <label className="sr-only" htmlFor={'role-' + user.id}>Rolle von {user.name}</label>
        <select id={'role-' + user.id} value={user.role} disabled={form.busy} onChange={e => change(`/api/accounts/people/${user.id}/role`, { role: e.target.value })}>
          <option value="member">Mitglied</option><option value="admin">Admin</option>
        </select>
        {user.id !== me.id && <button type="button" className="button danger-quiet" disabled={form.busy}
          onClick={() => { if (window.confirm(`${user.name} aus DKHub entfernen? Konten in den Apps bleiben bestehen.`)) change(`/api/accounts/people/${user.id}`, undefined, 'DELETE'); }}>Entfernen</button>}
      </div>
    </li>)}</ul>}
    {data?.invites.length > 0 && <p>Offene Einladungen: {data.invites.map(item => <span key={item.id}>{roleName(item.role)} bis {dateFormat.format(new Date(item.expires * 1000))}{' '}
      <button type="button" className="button quiet" onClick={() => change(`/api/accounts/invites/${item.id}`, undefined, 'DELETE')}>Zurückziehen</button></span>)}</p>}
    {invite ? <InviteLink invite={invite} onClose={() => { setInvite(null); load(); }} /> :
      <div className="service-actions">
        <label className="sr-only" htmlFor="invite-role">Rolle der eingeladenen Person</label>
        <select id="invite-role" value={role} onChange={e => setRole(e.target.value)}><option value="member">als Mitglied</option><option value="admin">als Admin</option></select>
        <button type="button" className="button primary" disabled={form.busy} onClick={() => form.run(async () => setInvite(await accountRequest('/api/accounts/invites', { role })))}>
          <Icon name="plus" size={16} />Person einladen</button>
      </div>}
    <Feedback message={form.message} />
  </section>;
}

export function AccountPanel({ onClose }) {
  const session = useSession();
  return <section className="settings-panel panel" aria-labelledby="account-title">
    <div className="panel-title"><div><span className="kicker">KONTO</span><h1 id="account-title">{session.user ? session.user.name : 'Konto'}</h1></div>
      <button className="button secondary" onClick={onClose}>Zurück</button></div>
    {!session.loaded ? <p>Einen Moment …</p>
      : session.user ? <>
        <p>Angemeldet als <strong>{session.user.name}</strong> ({roleName(session.user.role)}).</p>
        <div className="service-actions"><button type="button" className="button secondary" onClick={signOut}>Abmelden</button></div>
        <PasswordForm />
        {session.user.role === 'admin' && <People me={session.user} />}
      </>
      : session.setupRequired ? <SetupForm /> : <LoginForm />}
  </section>;
}
