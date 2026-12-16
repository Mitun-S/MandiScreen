// Works without a connection: every page and price file is fetched fresh when possible, and the last copy is kept for offline use.
// Network first, so nobody ever sees old prices while online. Today's live price (/api/) and the video are never stored.
const CACHE = 'mandiscreen-v1'
const FIRST = ['/', '/data/index.json', '/data/validation.json', '/data/example.json', '/data/states.json']

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(FIRST)).then(() => self.skipWaiting()))
})
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()))
self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url)
  if (event.request.method !== 'GET' || url.origin !== location.origin || url.pathname.startsWith('/api/') || url.pathname.endsWith('.mp4')) return
  event.respondWith(
    fetch(event.request)
      .then((reply) => {
        if (reply.ok) {
          const copy = reply.clone()
          caches.open(CACHE).then((cache) => cache.put(event.request, copy))
        }
        return reply
      })
      .catch(() => caches.match(event.request).then((saved) => saved || (event.request.mode === 'navigate' ? caches.match('/') : Response.error()))),
  )
})
