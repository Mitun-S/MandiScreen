import { agedToday, daysBetween, indiaToday } from './age'
import type { LivePrice as ApiLivePrice, Market as ApiMarket } from './api-types'
import { inHand, kmBetween, lowestPrice, NO_EXTRAS, oddPrice, roadKm, vehicle, type Spot, type Stop, type Trip } from './trip'

export { kmBetween, type Spot, type Trip }

export type Role = 'sell' | 'buy'
/** Every crop has the same checks; each crop's model is trained on its own 2014-2024 prices (pipeline/train_multicrop.py). */
export const CROPS = ['onion', 'tomato', 'potato', 'carrot'] as const
export type Crop = (typeof CROPS)[number]
/** Crop markets have ids like tomato-tn-kangayam. Onion ids have no prefix. */
export const cropOf = (id?: string): Crop => CROPS.find((c) => c !== 'onion' && id?.startsWith(`${c}-`)) ?? 'onion'
/** look and repeat: wholesale markets. stale: a farmers' market whose price board has not moved. */
export type Flag = 'look' | 'repeat' | 'stale' | 'normal' | 'weak'
export type Why = 'steady' | 'still' | 'low' | 'high' | 'normal' | 'repeat' | 'same' | 'up' | 'down' | 'updated' | 'days' | 'middle' | 'alone' | 'rare'
export type Verdict = 'low' | 'fair' | 'high' | 'unknown'
export type Span = { from: string; to: string }

/** See docs/data-format.md for what each field means. Prices are rupees per 100 kg. */
export type Market = {
  id: string
  place: string
  name: string
  local?: string
  state: string
  district: string
  /** The district in the language of its state. */
  districtLocal?: string
  kind: 'wholesale' | 'farmers'
  label?: string
  /** big or small for onions; the crop's name for the other crops */
  onion: 'big' | 'small' | Exclude<Crop, 'onion'>
  lat?: number
  lon?: number
  exact?: boolean
  price: number
  low: number
  high: number
  date: string
  /** Days from the price's date to today (web/src/age.ts). */
  daysOld: number
  near?: number
  nearCount?: number
  nearKm?: number
  gapPct?: number
  usualGapPct?: number
  rank?: number
  flag: Flag
  quiet?: number
  why: Why[]
  repeats?: number
  /** Farmers' markets: reports in a row with the same price, and how far nearby boards have moved since, in percent.
   *  No drift means the board changed within its last 3 reports, or its neighbours moved without leaving it behind. */
  sameFor?: number
  drift?: number
  rain14?: number
  /** Official arrivals that day in tonnes, and what is usual for the month. Published for some states only. */
  arrivals?: { t: number; date: string; usual?: number }
  /** The last times this market's price was this unusual: how many cases, how many moved in the seller's (low) or buyer's (high) favour 3 to 10 days later, and the middle change in percent. `from: state` = too few cases here, so markets of the same kind in this state. */
  next?: { kind: 'low' | 'high'; n: number; better: number; median: number; from: 'market' | 'state' }
  days: number
  /** Days of prices needed before we judge. Only on weak markets. */
  need?: number
  first: string
  /** The numbers behind a wholesale verdict, each as [last 25 prices, usual here] (pipeline/score_markets.py, clues). */
  clues?: Record<'gap' | 'moves' | 'same' | 'level', [number, number]>
  /** Looked quiet, but there is a reason not to flag it. */
  guards?: ('above_peers' | 'thin_state' | 'variety_mismatch')[]
  /** Between the two limits: the AI does not call it either way. */
  borderline?: boolean
  block?: Span
  past?: Span[]
}

/** Fails to compile when the server's market (api-types.ts, made from its types) is no longer what the app expects. */
type Fits<A extends B, B> = A
export type ServedMarket = Fits<ApiMarket, Omit<Market, 'why'>>

export type StateInfo = { id: string; name: string; lang: string; markets: number; judged: number; thin: boolean }
export type Index = {
  asOf: string
  /** Missing for onion. */
  crop?: Crop
  totals: { rows: number; names: number; markets: number; firstDate: string; lastDate: string; rejected: number; stopped: number }
  states: StateInfo[]
  quietLimit: number
  /** Percent of movement nearby after which an unchanged price board counts as out of date. */
  boardLimit: number
  markets: Market[]
}
/** A market with no price for over 30 days (pipeline/archive.py): the last thing it reported, and where it is. */
export type Stopped = Pick<Market, 'id' | 'place' | 'name' | 'local' | 'state' | 'district' | 'districtLocal' | 'kind' | 'label' | 'onion' | 'lat' | 'lon' | 'price' | 'date' | 'days' | 'first'>
export type Series = { d: string[]; p: number[]; n: (number | null)[] }
export type Outline = { id: string; name: string; rings: [number, number][][] }

export type Case = { p: number[]; quiet: number; old: number; flag: Flag }
export type CaseId = 'real' | 'ring1' | 'ring2' | 'resent'
export type Example = { market: string; state: string; d: string[]; near: number[]; oldLimit: number; cases: Record<CaseId, Case> }

export type Rate = { v: number; lo: number; hi: number }
export type Rings = { ring1: Rate; ring2: Rate }
/** One crop's model, tested on locked 2025-2026 prices (pipeline/crop_publish.py, ai_summary). */
export type CropAi = {
  trained: string
  tested: string
  blocks: number
  trainBlocks: number
  markets: number
  ringsFound: Rate
  flagsRight: Rate
  macroF1: Rate
  realFlagged: number
  byState: { state: string; ringsFound: number }[]
  /** States with too few markets for their own limit: the AI abstains there. */
  thin: string[]
}
/** pipeline/coverage.py: what each crop has in each state. */
export type Coverage = { asOf: Record<Crop, string>; cells: { crop: Crop; state: string; live: number; judged: number; notYet: Partial<Record<Why, number>>; stopped: number }[] }
export type Validation = {
  /** Onion's own summary, in the same shape as the other crops'. */
  ai?: CropAi
  blocks: number
  markets: number
  states: number
  limit: number
  trained: { blocks: number; markets: number; from: number; to: number }
  methods: ({ id: 'old' | 'rule' | 'ai'; innocent: Rate; real: Rate } & Rings)[]
  byState: ({ state: string; blocks: number; markets: number; innocent: Rate } & Rings)[]
  strength: Record<'weak' | 'medium' | 'strong', Rings>
  clues: { k: string; share: number }[]
  /** Looking back at price boards: how often a stale one fell in line when it was finally changed. */
  boards?: { markets: number; reports: number; episodes: number; right: Rate; ordinary: number; now: number }
  /** How well the AI spots a kind of ring that was left out of its training. */
  newRing?: Rings
  newState?: { states: number; ringsFound: [number, number]; flagsRight: [number, number] }
  /** All markets: after an unusually low (high) price, the share that was higher (lower) 3 to 10 days later, next to ordinary days. */
  next?: Record<'low' | 'high', { n: number; better: number; median: number; ordinary: number }>
  /** A real-world test: what the AI said about a market around a public statement that traders collude there. */
  case?: { market: string; claim: { date: string; source: string; url: string }; trainedWithout: string; flagged: boolean; block: { from: string; to: string; score: number; label: string } | null }
  /** Which label caught what: the share marked "look" and the share marked "repeat", with rings planted and on untouched prices. */
  labels?: Record<'real' | 'ring1' | 'ring2', { look: number; repeat: number }>
  /** Our prices against a second official source. `same` is 0-1. */
  crossCheck?: { compared: number; same: number; sources: string[] }
}

const cache = new Map<string, Promise<unknown>>()

/** The free host sends files uncompressed, so deploy/hf_static.py adds gzipped copies there (index.json: index.jsonz) and says so in the page. */
export const packedHost = () => !!document.querySelector('meta[name=packed]') && 'DecompressionStream' in window

async function readJson<T>(path: string): Promise<T> {
  // Price lines are small and stay plain files.
  if (packedHost() && !path.startsWith('/data/series/'))
    try {
      const r = await fetch(`${path}z`)
      if (r.ok && r.body) return (await new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).json()) as T
    } catch {
      // The plain file is always there too.
    }
  const r = await fetch(path)
  if (!r.ok) throw new Error(`Could not load ${path}`)
  return (await r.json()) as T
}

/** Fetch a JSON file once and reuse it. A failed request is forgotten so it can be retried. */
export function load<T>(path: string): Promise<T> {
  let hit = cache.get(path) as Promise<T> | undefined
  if (!hit) {
    hit = readJson<T>(path)
    hit.catch(() => cache.delete(path))
    cache.set(path, hit)
  }
  return hit
}

/**
 * Today's price and the "Was this useful?" votes need the site's server (server/site.py), and each is switched on
 * separately there: today's price with the owner's data.gov.in key, votes with lasting storage. /api/health says
 * which are on (under /api/, so the service worker never keeps an old answer), and api: 1 when the typed API is there,
 * which also makes the PDF report. A copy of the site served as plain files has no such reply, so these parts stay
 * hidden there instead of failing quietly.
 *
 * Markets and price lines are read from the published files everywhere. The server hands out the very same files, its
 * API answers from them (tests/test_api.py compares every market), and files are what the phone can keep for offline use.
 */
export type ServerFeatures = { live: boolean; votes: boolean; api: boolean; /** The key a browser needs to ask for notifications (server/push.py); null where there are none. */ push: string | null }
const NO_SERVER: ServerFeatures = { live: false, votes: false, api: false, push: null }
let features: Promise<ServerFeatures> | null = null
export const serverFeatures = () =>
  (features ??= location.hostname.endsWith('.static.hf.space') // plain files there: nothing to ask
    ? Promise.resolve(NO_SERVER)
    : fetch('/api/health')
    .then(async (r) => {
      if (!r.ok || !(r.headers.get('content-type') ?? '').includes('json')) return NO_SERVER
      const h = (await r.json()) as { livePrices?: unknown; votes?: unknown; api?: unknown; push?: unknown }
      return { live: h.livePrices === true, votes: h.votes === true, api: h.api === 1, push: typeof h.push === 'string' ? h.push : null }
    })
    .catch(() => NO_SERVER))
/** The original Cloudflare functions sit at /api/, the typed server at /api/v1/. */
export const apiPath = (f: ServerFeatures, name: string) => (f.api ? `/api/v1/${name}` : `/api/${name}`)

/**
 * Where there is no server (a static site), today's prices are fetched while the site is built, with the owner's key
 * kept on the build machine (web/scripts/today.ts), and published as data/today.json. Without that file: none.
 */
export type LivePrice = { price?: number; date?: string }
let today: Promise<Record<string, LivePrice>> | null = null
export const todaysPrices = () =>
  (today ??= readJson<{ markets?: Record<string, LivePrice> }>('/data/today.json').then(
    (d) => d.markets ?? {},
    (): Record<string, LivePrice> => ({}),
  ))

/** Today's price for one market: from the site's server when it has one switched on, else from the build's file. */
export const livePrice = async (id: string): Promise<LivePrice> => {
  const server = await serverFeatures()
  if (!server.live) return (await todaysPrices())[id] ?? {}
  const reply = await fetch(`${apiPath(server, 'live')}?market=${encodeURIComponent(id)}`)
  if (!reply.ok) return {}
  const { price, date } = (await reply.json()) as ApiLivePrice
  return price == null ? {} : { price, date }
}

export const rupees = (n: number) => `₹${n.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
/** Price per kilo: 2400 becomes ₹24, 2151 becomes ₹21.5. */
export const kilo = (per100: number) => `₹${(per100 / 100).toLocaleString('en-IN', { maximumFractionDigits: 1 })}`

/** Is today's price low or high? It must be unusual for this market AND really differ from the nearby price. Without a history, the plain gap decides. */
export function verdictOf(m: Market): Verdict {
  if (m.gapPct == null) return 'unknown'
  if (m.rank != null) return m.rank >= 0.9 && m.gapPct <= -3 ? 'low' : m.rank <= 0.1 && m.gapPct >= 3 ? 'high' : 'fair'
  return m.gapPct <= -15 ? 'low' : m.gapPct >= 15 ? 'high' : 'fair'
}

/** A low price is bad news for a seller and good news for a buyer. */
export function toneOf(v: Verdict, role: Role): 'good' | 'bad' | 'plain' {
  if (v === 'low') return role === 'sell' ? 'bad' : 'good'
  if (v === 'high') return role === 'sell' ? 'good' : 'bad'
  return 'plain'
}

export const isFlagged = (m: Market) => m.flag === 'look' || m.flag === 'repeat' || m.flag === 'stale'
/** How unusual a market's pattern is, for sorting: quietness for wholesale, distance from nearby boards for farmers' markets. */
export const patternOf = (m: Market) => m.quiet ?? Math.abs(m.drift ?? 0)
export const FRESH_DAYS = 7
/** How far it makes sense to travel. Farmers' markets serve one neighbourhood, wholesale loads go further. */
export const REACH_KM = { farmers: 60, wholesale: 200 }

export const spotOf = (m: Pick<Market, 'lat' | 'lon'>): Spot | null => (m.lat != null && m.lon != null ? { lat: m.lat, lon: m.lon } : null)

/** A crop's page, with every price's age counted from today. */
export const loadIndex = (crop: Crop) => load<Index>(crop === 'onion' ? '/data/index.json' : `/data/crops/${crop}.json`).then((page) => agedToday(page))

/** Markets that stopped reporting live in a file of their own, loaded only when one is looked for. */
export const loadStopped = (crop: Crop) => load<{ markets: Stopped[] }>(`/data/stopped/${crop}.json`).then((x) => x.markets)

/** The nearest markets with a price from the last week, any kind, for a market or state that has none. */
export function nearestLive(from: Spot, all: Market[], onion: Market['onion'], n = 5) {
  return all
    .flatMap((m) => {
      const there = spotOf(m)
      return there && m.onion === onion && m.daysOld <= FRESH_DAYS ? [{ market: m, km: roadKm(from, there) }] : []
    })
    .sort((a, b) => a.km - b.km)
    .slice(0, n)
}

/** A seller brings bags in a hired vehicle. A household buys a few kilos at a farmers' market; a shop buys more, wholesale. */
export const usualTrip = (kind: Market['kind'], role: Role): Trip =>
  role === 'sell' ? { ...NO_EXTRAS, bags: kind === 'farmers' ? 2 : 10, perKm: 25 } : kind === 'farmers' ? { ...NO_EXTRAS, bags: 0.25, perKm: 5 } : { ...NO_EXTRAS, bags: 5, perKm: 25 }
/** gain: rupees better for the whole load, after transport. landed: price per 100 kg with transport added, for a buyer. */
export type Better = { market: Market; km: number; gain: number; landed: number }

/** Nearby markets of the same kind and onion with a better price, best after paying for a return trip. */
export function betterNearby(from: Market, all: Market[], role: Role, trip: Trip): Better[] {
  const here = spotOf(from)
  if (!here) return []
  return all
    .flatMap((m) => {
      const there = spotOf(m)
      const diff = (m.price - from.price) * (role === 'sell' ? 1 : -1)
      if (!there || diff <= 0 || m.place === from.place || m.kind !== from.kind || m.onion !== from.onion || m.daysOld > FRESH_DAYS) return []
      if (kmBetween(here, there) > REACH_KM[from.kind]) return []
      if (oddPrice(m, m.price, role)) return []
      const km = roadKm(here, there)
      return [{ market: m, km, gain: diff * trip.bags - vehicle(km, trip), landed: m.price + vehicle(km, trip) / Math.max(trip.bags, 0.01) }]
    })
    .sort((a, b) => b.gain - a.gain)
}

/**
 * Every market a seller can reach, by what the load leaves in hand there. Counted from the seller's own place when it is
 * known, else from the market on screen. Best first; odd prices come last. today: newer prices from the daily list, where there are any.
 */
export function sellerStops(from: Market, all: Market[], trip: Trip, origin: Spot | null, today: Record<string, LivePrice>): Stop<Market>[] {
  const here = origin ?? spotOf(from)
  const now = indiaToday()
  return all
    .flatMap((m) => {
      if (m.kind !== from.kind || m.onion !== from.onion) return []
      const newer = today[m.id]
      const { price, date } = newer?.price && newer.date && newer.date > m.date ? { price: newer.price, date: newer.date } : m
      if (daysBetween(date, now) > FRESH_DAYS) return []
      const there = spotOf(m)
      const sameTown = !origin && m.place === from.place
      if (!sameTown && (!here || !there || kmBetween(here, there) > REACH_KM[from.kind])) return []
      const km = sameTown ? 0 : Math.max(1, roadKm(here!, there!))
      return [{ market: m, price, date, km, hand: inHand(price, km, trip), floor: lowestPrice(km, trip), odd: oddPrice(m, price, 'sell') }]
    })
    .sort((a, b) => Number(a.odd) - Number(b.odd) || b.hand - a.hand || a.km - b.km)
}
/** Newer prices of all markets at once. A site with its own server is asked one market at a time (livePrice), so there: none. */
export const newerPrices = async () => ((await serverFeatures()).live ? {} : todaysPrices())

/**
 * The market to open first, or when a state is chosen: a wholesale market the AI has judged, with a price from the last
 * week. Tamil Nadu has farmers' markets only, so there it is one of those. A market marked "worth a closer look" gets no
 * extra points: the first page should not single out one real market.
 */
export function storyMarket(index: Index, state?: string) {
  const trip = usualTrip('wholesale', 'sell')
  const points = (m: Market) =>
    (m.daysOld <= 3 ? 12 : m.daysOld <= FRESH_DAYS ? 10 : 0) +
    (m.kind === 'wholesale' && m.quiet != null ? 8 : 0) +
    (m.flag === 'normal' ? 4 : 0) +
    (verdictOf(m) === 'low' ? 2 : 0) +
    // A market whose own past says something clear about waiting makes the best first example.
    (m.next?.kind === 'low' && m.next.from === 'market' && m.next.n >= 8 && m.next.better / m.next.n >= 0.6 ? 2 : 0) +
    (m.onion !== 'small' ? 1 : 0)
  const unusual = (m: Market) => Math.abs((m.gapPct ?? 0) - (m.usualGapPct ?? 0))
  const pool = index.markets.filter((m) => !state || m.state === state)
  const top = pool.map((m) => ({ m, p: points(m) })).sort((a, b) => b.p - a.p || unusual(b.m) - unusual(a.m)).slice(0, 25)
  return (top.find((x) => x.p === top[0].p && (betterNearby(x.m, index.markets, 'sell', trip)[0]?.gain ?? 0) > 0) ?? top[0])?.m
}

/** Groups on the overview page. Today's words (low, high, a flag) only count prices from the last week. */
export const GROUPS = ['low', 'high', 'look', 'repeat', 'stale', 'weak'] as const
export type Group = (typeof GROUPS)[number]
export const inGroup = (m: Market, g: Group) => (g === 'weak' ? m.flag === 'weak' : m.daysOld <= FRESH_DAYS && (g === 'low' || g === 'high' ? verdictOf(m) === g : m.flag === g))
