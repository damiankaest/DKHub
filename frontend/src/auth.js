import { useEffect, useState } from 'react';

let answer = { required: true, privileged: true };
let request;

// The server decides whether admin actions need a password. Ask until it has answered once.
function useAuth() {
  const [value, setValue] = useState(answer);
  useEffect(() => {
    request ||= fetch('/api/auth').then(res => {
      if (!res.ok) throw new Error();
      return res.json();
    }).then(data => {
      const required = data.password_required !== false;
      // Older servers did not send the second flag; they used one switch for everything.
      answer = { required, privileged: data.privileged_password_required ?? required };
    }).catch(() => { request = undefined; });
    let mounted = true;
    request.then(() => { if (mounted) setValue(answer); });
    return () => { mounted = false; };
  }, []);
  return value;
}

// Tiles, themes and the chat: can be opened up with DKHUB_NO_AUTH=1.
export function useAuthRequired() {
  return useAuth().required;
}

// Docker services, API keys and DKForge: the server always asks for the password.
export function usePrivilegedAuthRequired() {
  return useAuth().privileged;
}
