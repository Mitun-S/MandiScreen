// GET /api/live?mandi=yeola -> today's onion price for one mandi, if it has been reported yet.
// The page works without this. It only adds a "reported today" line when there is something newer than the saved data.
import { mandiId } from '../../src/names'

type Row = { market: string; commodity: string; arrival_date: string; min_price: number; max_price: number; modal_price: number }
type Context = { request: Request; env: { DATA_GOV_KEY?: string }; waitUntil(work: Promise<unknown>): void }

const FEED = 'https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070'
// The shared sample key published in data.gov.in's API docs. Set DATA_GOV_KEY to use your own.
const SAMPLE_KEY = '579b464db66ec23bdd000001cdd3946e44ce4aad7209ff7b23ac571b'

const reply = (body: object, seconds: number, status = 200) =>
  Response.json(body, { status, headers: { 'Cache-Control': `public, max-age=${seconds}` } })

export async function onRequestGet({ request, env, waitUntil }: Context) {
  const url = new URL(request.url)
  const id = url.searchParams.get('mandi') ?? ''
  if (!/^[a-z0-9-]{2,90}$/.test(id)) return reply({ error: 'Unknown mandi' }, 0, 400)

  const saved = (await caches.open('live')) as Cache
  const key = new Request(`${url.origin}/api/live?mandi=${id}`)
  const hit = await saved.match(key)
  if (hit) return hit

  // Only look up mandis we publish, so this cannot be used as an open proxy.
  const list = (await (await fetch(`${url.origin}/data/mandis.json`)).json()) as { mandis: { id: string; name: string }[] }
  const mandi = list.mandis.find((m) => m.id === id)
  if (!mandi) return reply({ error: 'Unknown mandi' }, 300, 404)

  const ask = new URL(FEED)
  ask.search = new URLSearchParams({
    'api-key': env.DATA_GOV_KEY || SAMPLE_KEY,
    format: 'json',
    limit: '10',
    'filters[state.keyword]': 'Maharashtra',
    'filters[commodity]': 'Onion',
    'filters[market]': mandi.name.replace(/[()]/g, ' ').trim(),
  }).toString()

  let out: Response
  try {
    const feed = await fetch(ask, { signal: AbortSignal.timeout(4000) })
    const rows = ((await feed.json()) as { records?: Row[] }).records
    if (!rows) throw new Error('no records')
    // The feed matches loosely: "Onion" also returns "Onion Green", and a name can match other mandis.
    const mine = rows.filter((r) => r.commodity === 'Onion' && mandiId(r.market) === id && r.modal_price > 0)
    if (!mine.length) out = reply({ price: null }, 900)
    else {
      // Rows can come from several days, so keep only the newest one and report its date.
      const dated = mine.map((r) => ({ day: r.arrival_date.split('/').reverse().join('-'), price: Number(r.modal_price) }))
      const newest = dated.reduce((a, b) => (b.day > a.day ? b : a)).day
      const prices = dated.filter((r) => r.day === newest).map((r) => r.price).sort((a, b) => a - b)
      const mid = prices.length >> 1
      const price = prices.length % 2 ? prices[mid] : (prices[mid - 1] + prices[mid]) / 2
      out = reply({ price: Math.round(price), date: newest }, 1800)
    }
  } catch {
    return reply({ price: null, unavailable: true }, 60)
  }
  waitUntil(saved.put(key, out.clone()))
  return out
}
