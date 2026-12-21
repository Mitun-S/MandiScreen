// GET /api/live?market=tn-vadavalli -> today's onion price for one market, if it has been reported yet.
// GET /api/live?market=tomato-tn-kurichi -> the same for tomato, potato or carrot.
// The page works without this. It only adds a "new today" line when there is something newer than the saved data.
import { marketKey, otherSpellings } from '../../src/names.ts'

type Row = { market: string; commodity: string; variety: string; arrival_date: string; modal_price: number | string }
type Market = { id: string; place: string; name: string; state: string; onion: string; price: number }
type Context = { request: Request; env: { DATA_GOV_KEY?: string }; waitUntil(work: Promise<unknown>): void }

const FEED = 'https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070'
// Only the owner's own key (DATA_GOV_KEY, a Pages secret). Never the shared sample key from data.gov.in's docs:
// without a key the answer is "unavailable" and the page works from the saved data (the same as server/site.py).
// The feed's own name for a state, where it differs from ours.
const FEED_STATE: Record<string, string> = { KL: 'Keralam' }
// The other crops: their market ids start with the crop, and the feed spells the crop like this.
const CROPS: Record<string, string> = { tomato: 'Tomato', potato: 'Potato', carrot: 'Carrot' }

const reply = (body: object, seconds: number, status = 200) =>
  Response.json(body, { status, headers: { 'Cache-Control': `public, max-age=${seconds}` } })

/** Is this row about our market and our crop (and type of onion), with a price that can be right? */
function belongs(row: Row, market: Market, commodity: string) {
  const price = Number(row.modal_price)
  return (
    // The feed matches loosely: "Onion" also returns "Onion Green", and a name can match other markets.
    row.commodity === commodity &&
    `${market.state.toLowerCase()}-${marketKey(row.market, market.state)}` === market.place &&
    (commodity !== 'Onion' || market.state !== 'KL' || (row.variety === 'Small') === (market.onion === 'small')) &&
    // A jump this big overnight is a typing error, or the other type of onion.
    price > market.price / 2 &&
    price < market.price * 2
  )
}

export async function onRequestGet({ request, env, waitUntil }: Context) {
  const url = new URL(request.url)
  const id = url.searchParams.get('market') ?? url.searchParams.get('mandi') ?? ''
  if (!/^[a-z0-9-]{2,120}$/.test(id)) return reply({ error: 'Unknown market' }, 0, 400)

  if (!env.DATA_GOV_KEY?.trim()) return reply({ price: null, unavailable: true }, 300)

  const saved = (await caches.open('live')) as Cache
  const key = new Request(`${url.origin}/api/live?market=${id}`)
  const hit = await saved.match(key)
  if (hit) return hit

  // Only look up markets we publish, so this cannot be used as an open proxy.
  const crop = Object.keys(CROPS).find((c) => id.startsWith(`${c}-`))
  const commodity = crop ? CROPS[crop] : 'Onion'
  const index = (await (await fetch(`${url.origin}/data/${crop ? `crops/${crop}` : 'index'}.json`)).json()) as { states: { id: string; name: string }[]; markets: Market[] }
  const market = index.markets.find((m) => m.id === id)
  const state = market && (FEED_STATE[market.state] ?? index.states.find((s) => s.id === market.state)?.name)
  if (!market || !state) return reply({ error: 'Unknown market' }, 300, 404)

  const ask = new URL(FEED)
  ask.search = new URLSearchParams({
    'api-key': env.DATA_GOV_KEY.trim(),
    format: 'json',
    limit: '10',
    'filters[state.keyword]': state,
    'filters[commodity]': commodity,
    'filters[market]': [market.name, ...otherSpellings(market.place.slice(3), market.state)].join(' ').replace(/[^\p{L}\p{N}]+/gu, ' ').trim(),
  }).toString()

  let out: Response
  try {
    const feed = await fetch(ask, { signal: AbortSignal.timeout(4000) })
    const rows = ((await feed.json()) as { records?: Row[] }).records
    if (!rows) throw new Error('no records')
    const mine = rows.filter((r) => belongs(r, market, commodity))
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
