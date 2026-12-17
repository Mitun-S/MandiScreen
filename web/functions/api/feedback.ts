// POST /api/feedback {"market": "tn-kangayam", "useful": true}  -> stores one anonymous vote.
// GET  /api/feedback                                         -> {"yes": 12, "no": 3, "markets": 9, "since": "2026-12-17"}
// A vote is the whole record: the day, yes or no, and the market. Nothing about the person is kept. To count one vote per
// person, market and day, a one-way hash of the address is kept for two days, then deleted by itself.
type KV = {
  get(key: string): Promise<string | null>
  put(key: string, value: string, options?: { expirationTtl?: number }): Promise<void>
  list(options: { prefix: string; cursor?: string; limit?: number }): Promise<{ keys: { name: string }[]; list_complete: boolean; cursor?: string }>
}
type Context = { request: Request; env: { FEEDBACK?: KV }; waitUntil(work: Promise<unknown>): void }

const json = (body: object, status = 200, seconds = 0) => Response.json(body, { status, headers: { 'Cache-Control': `public, max-age=${seconds}` } })

async function hash(text: string) {
  const bytes = new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text)))
  return [...bytes.slice(0, 8)].map((b) => b.toString(16).padStart(2, '0')).join('')
}

export async function onRequestPost({ request, env }: Context) {
  if (!env.FEEDBACK) return json({ error: 'Feedback is not set up here' }, 503)
  let body: { market?: unknown; useful?: unknown }
  try {
    body = await request.json()
  } catch {
    return json({ error: 'Send JSON' }, 400)
  }
  const market = typeof body.market === 'string' && /^[a-z0-9-]{2,120}$/.test(body.market) ? body.market : null
  if (!market || typeof body.useful !== 'boolean') return json({ error: 'Send a market and useful: true or false' }, 400)
  // Only markets we publish: each has its own price file. An unknown address gets the home page instead, which is not JSON.
  const known = await fetch(new URL(`/data/series/${market}.json`, request.url), { method: 'HEAD' })
  if (!known.ok || !(known.headers.get('content-type') ?? '').includes('json')) return json({ error: 'Unknown market' }, 404)
  const day = new Date().toISOString().slice(0, 10)
  const seen = `seen:${day}:${market}:${await hash(`${request.headers.get('CF-Connecting-IP') ?? ''}|${day}|${market}`)}`
  if (await env.FEEDBACK.get(seen)) return json({ ok: true, counted: false })
  await env.FEEDBACK.put(seen, '1', { expirationTtl: 2 * 86400 })
  await env.FEEDBACK.put(`vote:${day}:${body.useful ? 'yes' : 'no'}:${market}:${crypto.randomUUID()}`, '1')
  return json({ ok: true, counted: true })
}

export async function onRequestGet({ request, env, waitUntil }: Context) {
  const empty = { yes: 0, no: 0, markets: 0, since: null }
  if (!env.FEEDBACK) return json(empty)
  // Counting means listing every vote, so the answer is kept for five minutes.
  const saved = await caches.open('feedback')
  const key = new Request(new URL('/api/feedback', request.url).toString())
  const hit = await saved.match(key)
  if (hit) return hit
  try {
    let yes = 0
    let no = 0
    let since = ''
    const markets = new Set<string>()
    let cursor: string | undefined
    do {
      const page = await env.FEEDBACK.list({ prefix: 'vote:', cursor, limit: 1000 })
      for (const { name } of page.keys) {
        const [, day, answer, market] = name.split(':')
        if (answer === 'yes') yes++
        else no++
        markets.add(market)
        if (!since || day < since) since = day
      }
      cursor = page.list_complete ? undefined : page.cursor
    } while (cursor)
    const out = json({ yes, no, markets: markets.size, since: since || null }, 200, 300)
    waitUntil(saved.put(key, out.clone()))
    return out
  } catch {
    return json(empty)
  }
}
