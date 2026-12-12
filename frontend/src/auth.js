import { useEffect, useState } from 'react';

let answer = { required: true, privileged: true };
let request;
const listeners = new Set();

function ask() {
  request = fetch('/api/auth').then(res => {
    if (!res.ok) throw new Error();
    return res.json();
  }).then(data => {
    const required = data.password_required !== false;
    // Older servers did not send the second flag; they used one switch for everything.
    answer = { required, privileged: data.privileged_password_required ?? required };
    listeners.forEach(listener => listener(answer));
  }).catch(() => { request = undefined; });
  return request;
}

// After signing in or out: a signed-in admin needs no password fields.
export function refreshAuth() { ask(); }

// The server decides whether admin actions need a password. Ask until it has answered once.
function useAuth() {
  const [value, setValue] = useState(answer);
  useEffect(() => {
    listeners.add(setValue);
    (request || ask()).then(() => setValue(answer));
    return () => listeners.delete(setValue);
  }, []);
  return value;
}

// Tiles, themes and the chat: can be opened up with DKHUB_NO_AUTH=1.
export function useAuthRequired() {
  return useAuth().required;
}

// Docker services, API keys and DKForge: the server always asks for the password (or an admin account).
export function usePrivilegedAuthRequired() {
  return useAuth().privileged;
}
