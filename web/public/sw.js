// Works without a connection: every page and price file is fetched fresh when possible, and the last copy is kept for offline use.
// Network first, so nobody ever sees old prices while online. Today's live price (/api/) and the video are never stored.
const CACHE = 'mandiscreen-v2'
const FOLLOW = 'mandiscreen-follow' // what the reader follows, written by src/Follow.tsx; must outlive new versions
const FIRST = ['/', '/data/index.json', '/data/crops/available.json', '/data/coverage.json', '/data/validation.json', '/data/example.json', '/data/states.json']

const mine = (url) => url.origin === location.origin && !url.pathname.startsWith('/api/') && !url.pathname.endsWith('.mp4')

// Our own files are the same for everyone, so a saved copy counts even when the host marks its replies "vary: Origin".
const SAVED = { ignoreVary: true }

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(FIRST)).then(() => self.skipWaiting()))
})
self.addEventListener('activate', (event) => {
  const old = caches.keys().then((names) => Promise.all(names.filter((n) => n !== CACHE && n !== FOLLOW).map((n) => caches.delete(n))))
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

// Notifications. The server sends an empty message; what to say is found here, in the reader's language, so the push service
// never learns which market it is about. Browsers want something shown for every message, so there is a general text too.
async function tellReader() {
  const box = await caches.open(FOLLOW)
  const mine = await (await box.match('/follow'))?.json().catch(() => null)
  const { made, alerts } = await fetch('/data/alerts.json', { cache: 'no-store' }).then((r) => r.json()).catch(() => ({ made: '', alerts: [] }))
  const news = mine ? alerts.filter((a) => mine.names[a.market] && a.found > mine.shown) : []
  if (mine && made) await box.put('/follow', new Response(JSON.stringify({ ...mine, shown: made })))
  const text = (a) => `${mine.names[a.market]}: ${mine.texts[a.kind].replace('{n}', Math.abs(Math.round(a.change ?? 0)))}`
  await self.registration.showNotification('MandiScreen', {
    body: news.length ? news.slice(0, 4).map(text).join('\n') : (mine?.texts.any ?? ''),
    tag: 'news', icon: '/icon-192.png', data: { url: news.length === 1 ? `/#/market/${news[0].market}` : '/' },
  })
}
self.addEventListener('push', (event) => event.waitUntil(tellReader()))
self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  event.waitUntil(clients.openWindow(event.notification.data.url))
})
