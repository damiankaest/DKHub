import { useSyncExternalStore } from 'react';
import { refreshAuth } from './auth';

// Who is signed in. The token lives in localStorage, which belongs to exactly this address and port:
// the apps on other ports of the same host never see it (a cookie would be sent to them too).
const KEY = 'dkhub-session';
const nativeFetch = window.fetch.bind(window);
let state = { loaded: false, setupRequired: false, user: null };
const listeners = new Set();

export function sessionToken() {
  try { return localStorage.getItem(KEY) || ''; } catch { return ''; }
}
function storeToken(token) {
  try { token ? localStorage.setItem(KEY, token) : localStorage.removeItem(KEY); } catch { /* private mode */ }
}
function update(next) {
  state = { ...state, ...next, loaded: true };
  listeners.forEach(listener => listener());
  refreshAuth();
}

// Every request to this DKHub's API carries the token; requests to other sites never do.
window.fetch = (input, init = {}) => {
  const url = new URL(typeof input === 'string' ? input : input.url, location.href);
  const token = sessionToken();
  if (token && url.origin === location.origin && url.pathname.startsWith('/api/')) {
    const headers = new Headers(init.headers || (input instanceof Request ? input.headers : undefined));
    if (!headers.has('X-DKHub-Session')) headers.set('X-DKHub-Session', token);
    init = { ...init, headers };
  }
  return nativeFetch(input, init);
};

async function send(path, body, method = 'POST') {
  const response = await fetch(path, { method, headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = Array.isArray(data.detail) ? 'Bitte prüfe die Eingaben (Passwort mindestens 8 Zeichen).' : data.detail;
    throw Object.assign(new Error(detail || 'Das hat nicht geklappt.'), { status: response.status });
  }
  return data;
}
export const accountRequest = send;

export async function loadSession() {
  try {
    const data = await send('/api/accounts/session', undefined, 'GET');
    if (!data.user && sessionToken()) storeToken('');  // Expired or removed: forget it.
    update({ setupRequired: data.setup_required, user: data.user });
  } catch { update({}); }
}

// setup, login and accepting an invitation all answer with a token and the person.
export async function signIn(path, body) {
  const data = await send(path, body);
  storeToken(data.token);
  update({ setupRequired: false, user: data.user });
  return data.user;
}

export async function signOut() {
  try { await send('/api/accounts/logout', {}); } catch { /* signed out locally anyway */ }
  storeToken('');
  update({ user: null });
}

function subscribe(listener) { listeners.add(listener); return () => listeners.delete(listener); }
export function useSession() {
  return useSyncExternalStore(subscribe, () => state, () => state);
}

loadSession();
