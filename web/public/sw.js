// Works without a connection: every page and price file is fetched fresh when possible, and the last copy is kept for offline use.
// Network first, so nobody ever sees old prices while online. Today's live price (/api/) and the video are never stored.
const CACHE = 'mandiscreen-v2'
const FIRST = ['/', '/data/index.json', '/data/crops/available.json', '/data/coverage.json', '/data/validation.json', '/data/example.json', '/data/states.json']

const mine = (url) => url.origin === location.origin && !url.pathname.startsWith('/api/') && !url.pathname.endsWith('.mp4')

// Our own files are the same for everyone, so a saved copy counts even when the host marks its replies "vary: Origin".
const SAVED = { ignoreVary: true }

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(FIRST)).then(() => self.skipWaiting()))
})
self.addEventListener('activate', (event) => {
  const old = caches.keys().then((names) => Promise.all(names.filter((n) => n !== CACHE).map((n) => caches.delete(n))))
  event.waitUntil(old.then(() => self.clients.claim()))
})
// On the first visit the page loads its code, fonts and prices before this file is in charge. The page sends their
// addresses (src/main.tsx), so the app opens offline after one visit, not two.
self.addEventListener('message', (event) => {
  const wanted = (Array.isArray(event.data) ? event.data : []).filter((u) => mine(new URL(u, location.origin)))
  event.waitUntil(caches.open(CACHE).then((cache) => Promise.all(wanted.map(async (u) => (await cache.match(u, SAVED)) || cache.add(u).catch(() => {})))))
})
self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET' || !mine(new URL(event.request.url))) return
  event.respondWith(
    fetch(event.request)
      .then((reply) => {
        if (reply.ok) {
          const copy = reply.clone()
          caches.open(CACHE).then((cache) => cache.put(event.request, copy))
        }
        return reply
      })
      .catch(() => caches.match(event.request, SAVED).then((saved) => saved || (event.request.mode === 'navigate' ? caches.match('/') : Response.error()))),
  )
})
