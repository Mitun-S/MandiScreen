// Today's price for a site served as plain files (a Hugging Face static Space, docs/DEPLOY_FREE.md): fetched while the site is built, with the
// owner's DATA_GOV_KEY from the build's environment, and written to public/data/today.json. The key is used only here,
// on the build machine, and never reaches the browser.
//
// The same rules as server/site.py /api/live: only markets the site publishes, the feed's row must be the same crop
// (and type of onion), the same market by web/src/names.ts, and a price within half to double the saved one (a bigger
// overnight jump is a typing error or the other onion); the newest day's middle price wins. The app shows it only when
// it is newer than the saved price. One request per state and crop (6 x 4, four at a time), not one per market.
//
// Never fails the build: without a key, or when data.gov.in is down, it writes no prices and says why.
//   node scripts/today.ts            (run from web/; Node 22.18+ runs TypeScript directly)

import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { pathToFileURL } from 'node:url'
import { marketKey } from '../src/names.ts'

const FEED = 'https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070'
const DATA = new URL('../public/data/', import.meta.url)
const OUT = new URL('today.json', DATA)
const COMMODITY: Record<string, string> = { onion: 'Onion', tomato: 'Tomato', potato: 'Potato', carrot: 'Carrot' }
const FEED_STATE: Record<string, string> = { KL: 'Keralam' } // the feed's own name, where it differs from ours
const PAGE = 1000
const BUDGET_MS = 240_000 // Render allows far longer builds; data.gov.in can take 30 s or more per answer
const AT_ONCE = 4 // requests in flight together, to stay polite to the feed

export type Market = { id: string; place: string; state: string; name: string; price: number; onion?: string; stopped?: boolean }
export type Row = { state?: string; market?: string; commodity?: string; variety?: string; arrival_date?: string; modal_price?: string }
type Price = { price: number; date: string }

const started = Date.now()
const read = (name: string) => JSON.parse(readFileSync(new URL(name, DATA), 'utf8'))

export function published() {
  const out: { crop: string; markets: Market[]; states: Map<string, string> }[] = []
  for (const [crop, file] of [['onion', 'index.json'], ['tomato', 'crops/tomato.json'], ['potato', 'crops/potato.json'], ['carrot', 'crops/carrot.json']]) {
    if (!existsSync(new URL(file, DATA))) continue
    const doc = read(file)
    // The feed of today's prices still names some markets whose price history has ended (data/stopped), so they are asked for too.
    const old = `stopped/${crop}.json`
    const stopped = existsSync(new URL(old, DATA)) ? read(old).markets.map((m: Market) => ({ ...m, stopped: true })) : []
    out.push({ crop, markets: [...doc.markets, ...stopped], states: new Map(doc.states.map((s: { id: string; name: string }) => [s.id, s.name])) })
  }
  return out
}

export function belongs(row: Row, m: Market, commodity: string): number | null {
  const price = Number(row.modal_price)
  if (!Number.isFinite(price) || row.commodity !== commodity) return null
  if (`${m.state.toLowerCase()}-${marketKey(String(row.market ?? ''), m.state)}` !== m.place) return null
  if (commodity === 'Onion' && m.state === 'KL' && (row.variety === 'Small') !== (m.onion === 'small')) return null
  const most = m.stopped ? 4 : 2 // an old price may be months away from today's, but not ten times
  return m.price / most < price && price < m.price * most ? price : null
}

export function newest(rows: Row[], m: Market, commodity: string): Price | null {
  const dated: [string, number][] = []
  for (const r of rows) {
    const p = belongs(r, m, commodity)
    if (p !== null) dated.push([String(r.arrival_date).split('/').reverse().join('-'), p])
  }
  if (!dated.length) return null
  const day = dated.reduce((a, [d]) => (d > a ? d : a), '')
  const prices = dated.filter(([d]) => d === day).map(([, p]) => p).sort((a, b) => a - b)
  const mid = prices.length >> 1
  return { price: Math.round(prices.length % 2 ? prices[mid] : (prices[mid - 1] + prices[mid]) / 2), date: day }
}

/** Markets the feed names that our pages do not know, live or stopped, so a new market is noticed instead of dropped in silence.
 *  Only rows of the crop itself: asked for Onion, the feed also sends Onion Green. */
export function unlisted(rows: Row[], state: string, places: Set<string>, commodity: string): string[] {
  const names = rows.filter((r) => r.commodity === commodity && r.market && !places.has(`${state.toLowerCase()}-${marketKey(r.market, state)}`)).map((r) => r.market!.trim())
  return [...new Set(names)].sort()
}

/** The newest day the feed has for a market it names, so a name with only old rows is not taken for a market that reports. */
export function lastDay(rows: Row[], name: string): string {
  return rows.filter((r) => r.market?.trim() === name).map((r) => String(r.arrival_date).split('/').reverse().join('-')).sort().at(-1) ?? ''
}

async function rowsFor(key: string, state: string, commodity: string): Promise<Row[]> {
  const rows: Row[] = []
  for (let offset = 0; ; offset += PAGE) {
    const q = new URLSearchParams({ 'api-key': key, format: 'json', limit: String(PAGE), offset: String(offset), 'filters[state.keyword]': state, 'filters[commodity]': commodity })
    let page: Row[] | undefined
    for (let attempt = 1; attempt <= 3 && page === undefined; attempt++) {
      if (Date.now() - started > BUDGET_MS) throw new Error('out of time')
      try {
        const r = await fetch(`${FEED}?${q}`, { signal: AbortSignal.timeout(30_000) })
        const body = (await r.json()) as { records?: Row[] }
        if (r.ok && Array.isArray(body.records)) page = body.records
      } catch {
        // retried below
      }
      if (page === undefined) await new Promise((ok) => setTimeout(ok, 3000 * attempt))
    }
    if (page === undefined) throw new Error('no answer')
    rows.push(...page)
    if (page.length < PAGE) return rows
  }
}

async function main() {
  const mixed = new Map<string, number>() // rows of other crops the feed sent along
  const key = (process.env.DATA_GOV_KEY ?? '').trim()
  const result = { fetchedAt: new Date().toISOString(), source: FEED, note: '', asked: 0, failed: [] as string[], rows: 0, unlisted: {} as Record<string, string[]>, markets: {} as Record<string, Price> }
  if (!key) {
    result.note = 'DATA_GOV_KEY is not set for this build, so there are no prices from today; the pages use the saved prices.'
  } else {
    const jobs: { crop: string; state: string; feedState: string; markets: Market[] }[] = []
    for (const { crop, markets, states } of published())
      // Every state, also one with no live market now: that is how a market that reports again is noticed.
      for (const state of states.keys()) {
        const feedState = FEED_STATE[state] ?? states.get(state)
        if (feedState) jobs.push({ crop, state, feedState, markets: markets.filter((x) => x.state === state) })
      }
    result.asked = jobs.length
    let next = 0
    const worker = async () => {
      while (next < jobs.length) {
        const { crop, state, feedState, markets } = jobs[next++]
        const commodity = COMMODITY[crop]
        let rows: Row[]
        try {
          rows = await rowsFor(key, feedState, commodity)
        } catch (e) {
          result.failed.push(`${state} ${crop}: ${(e as Error).message}`)
          continue
        }
        result.rows += rows.length
        const extra = unlisted(rows, state, new Set(markets.map((m) => m.place)), commodity)
        for (const r of rows) if (r.commodity !== commodity) mixed.set(`${r.commodity}`, (mixed.get(`${r.commodity}`) ?? 0) + 1)
        if (extra.length) result.unlisted[`${state} ${crop}`] = extra.map((n) => `${n} (${lastDay(rows, n)})`)
        for (const m of markets) {
          const p = newest(rows, m, commodity)
          if (p) result.markets[m.id] = p
        }
      }
    }
    await Promise.all(Array.from({ length: AT_ONCE }, worker))
    const n = Object.keys(result.markets).length
    result.note = `${n} markets have a price in the feed now (${result.rows} rows, ${result.asked} state-crop requests, ${result.failed.length} failed). The app shows one only when it is newer than the saved price.`
  }
  writeFileSync(OUT, JSON.stringify(result))
  for (const [where, names] of Object.entries(result.unlisted)) console.log(`not listed yet, ${where}: ${names.join('; ')}`)
  if (mixed.size) console.log(`rows of other crops, left out: ${[...mixed].map(([name, n]) => `${name} ${n}`).join(', ')}`)
  console.log(`today.json: ${result.note}${result.failed.length ? ` Failed: ${result.failed.join('; ')}` : ''}`)
}

// Run only as a script (node scripts/today.ts), not when tests/today.test.mjs imports the rules.
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href)
  main().catch((e) => {
    // Never fail the build over today's price.
    writeFileSync(OUT, JSON.stringify({ fetchedAt: new Date().toISOString(), note: `not fetched: ${(e as Error).message}`, markets: {} }))
    console.log(`today.json: not fetched (${(e as Error).message})`)
  })
