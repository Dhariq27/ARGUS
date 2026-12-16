/* ARGUS Investigator service worker (the admin app has no service worker).
 *
 * Caching policy (case data is sensitive):
 *  - The app shell (HTML, hashed JS/CSS bundles, icons, manifest, fonts) is cached so the app opens offline.
 *  - /api/* is NEVER cached or intercepted: case data, evidence and notes are not written to the device by
 *    this worker, and the API also sends Cache-Control: no-store. Offline, the app shows what is already in
 *    memory and disables actions until the connection returns.
 */
const VERSION = 'v2';                       // bump on any change to this file so installed apps update
const SHELL = `argus-shell-${VERSION}`;
const PRECACHE = ['/', '/manifest.webmanifest', '/icons/icon.svg', '/icons/icon-192.png', '/icons/icon-512.png',
  '/icons/maskable-512.png'];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(SHELL).then((c) => c.addAll(PRECACHE)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      // remove older shells, including the pre-ARGUS 'investigator-shell-*' caches
      .then((keys) => Promise.all(keys.filter((k) => (k.startsWith('argus-') || k.startsWith('investigator-')) && k !== SHELL)
        .map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);

  if (url.origin === self.location.origin && url.pathname.startsWith('/api/')) return; // network only, never cached

  // Navigations: network first so a fresh deploy is picked up; the cached shell when offline.
  if (req.mode === 'navigate') {
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res.ok) {                      // never keep an error page as the offline shell
            const copy = res.clone();
            caches.open(SHELL).then((c) => c.put('/', copy));
          }
          return res;
        })
        .catch(() => caches.match('/')),
    );
    return;
  }

  // Hashed build assets, icons and web fonts: cache first (content-addressed or static, not sensitive).
  const cacheable = (url.origin === self.location.origin && (url.pathname.startsWith('/assets/') || url.pathname.startsWith('/icons/')))
    || url.hostname === 'fonts.googleapis.com' || url.hostname === 'fonts.gstatic.com';
  if (cacheable) {
    event.respondWith(
      caches.match(req).then((hit) => hit || fetch(req).then((res) => {
        if (res.ok || res.type === 'opaque') {
          const copy = res.clone();
          caches.open(SHELL).then((c) => c.put(req, copy));
        }
        return res;
      })),
    );
  }
});
