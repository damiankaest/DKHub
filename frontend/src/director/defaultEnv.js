// Proposed for every service: DKHub is used over plain http in the home network, where
// apps would otherwise drop their sign-in cookie. Visible and removable in the form.
export const DEFAULT_ID = 'default-cookie';

export const defaultEnv = () => [{ id: DEFAULT_ID, key: 'INSECURE_COOKIES', value: '1',
  label: 'Anmeldung über http:// im Heimnetz (Standard). Nie für Zugriff aus dem Internet.' }];
