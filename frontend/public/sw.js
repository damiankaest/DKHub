// Makes DKHub installable as an app. It caches nothing: the Hub and its apps always come fresh from the
// server, so nobody sees an outdated library. Without a connection, a page explains why nothing loads.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));

const OFFLINE = `<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>DKHub nicht erreichbar</title><body style="font-family:system-ui,sans-serif;padding:2rem;max-width:32rem;margin:auto">
<h1>DKHub ist gerade nicht erreichbar</h1><p>Bist du im WLAN zu Hause? Läuft der DKHub-Rechner?</p>
<button onclick="location.reload()">Erneut versuchen</button></body></html>`;

self.addEventListener('fetch', event => {
  if (event.request.mode !== 'navigate') return;
  event.respondWith(fetch(event.request).catch(() => new Response(OFFLINE, { headers: { 'Content-Type': 'text/html; charset=utf-8' } })));
});
