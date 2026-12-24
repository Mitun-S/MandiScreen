import { agedToday } from './age'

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
  block?: Span
  past?: Span[]
}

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
export type Validation = {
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

/** Fetch a JSON file once and reuse it. A failed request is forgotten so it can be retried. */
export function load<T>(path: string): Promise<T> {
  let hit = cache.get(path) as Promise<T> | undefined
  if (!hit) {
    hit = fetch(path).then((r) => {
      if (!r.ok) throw new Error(`Could not load ${path}`)
      return r.json() as Promise<T>
    })
    hit.catch(() => cache.delete(path))
    cache.set(path, hit)
  }
  return hit
}

/**
 * Today's price and the "Was this useful?" votes need the site's server (server/site.py), and each is switched on
 * separately there: today's price with the owner's data.gov.in key, votes with lasting storage. /api/health says
 * which are on (under /api/, so the service worker never keeps an old answer). A copy of the site served as plain
 * files has no such reply, so both parts stay hidden there instead of failing quietly.
 */
export type ServerFeatures = { live: boolean; votes: boolean }
let features: Promise<ServerFeatures> | null = null
export const serverFeatures = () =>
  (features ??= fetch('/api/health')
    .then(async (r) => {
      if (!r.ok || !(r.headers.get('content-type') ?? '').includes('json')) return { live: false, votes: false }
      const h = (await r.json()) as { livePrices?: unknown; votes?: unknown }
      return { live: h.livePrices === true, votes: h.votes === true }
    })
    .catch(() => ({ live: false, votes: false })))

/**
 * Where there is no server (a static site), today's prices are fetched while the site is built, with the owner's key
 * kept on the build machine (web/scripts/today.ts), and published as data/today.json. Without that file: none.
 */
export type LivePrice = { price?: number; date?: string }
let today: Promise<Record<string, LivePrice>> | null = null
export const todaysPrices = () =>
  (today ??= fetch('/data/today.json')
    .then(async (r) => {
      if (!r.ok || !(r.headers.get('content-type') ?? '').includes('json')) return {} as Record<string, LivePrice>
      const d = (await r.json()) as { markets?: Record<string, LivePrice> }
      return d.markets ?? {}
    })
    .catch((): Record<string, LivePrice> => ({})))

/** Today's price for one market: from the site's server when it has one switched on, else from the build's file. */
export const livePrice = async (id: string): Promise<LivePrice> =>
  (await serverFeatures()).live
    ? ((await (await fetch(`/api/live?market=${encodeURIComponent(id)}`)).json()) as LivePrice)
    : ((await todaysPrices())[id] ?? {})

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

type Spot = { lat: number; lon: number }
export const spotOf = (m: Pick<Market, 'lat' | 'lon'>): Spot | null => (m.lat != null && m.lon != null ? { lat: m.lat, lon: m.lon } : null)

export function kmBetween(a: Spot, b: Spot) {
  const rad = Math.PI / 180
  const h = Math.sin(((b.lat - a.lat) * rad) / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(((b.lon - a.lon) * rad) / 2) ** 2
  return 12742 * Math.asin(Math.sqrt(h))
}

/** A crop's page, with every price's age counted from today. */
export const loadIndex = (crop: Crop) => load<Index>(crop === 'onion' ? '/data/index.json' : `/data/crops/${crop}.json`).then((page) => agedToday(page))

/** Markets that stopped reporting live in a file of their own, loaded only when one is looked for. */
export const loadStopped = (crop: Crop) => load<{ markets: Stopped[] }>(`/data/stopped/${crop}.json`).then((x) => x.markets)

/** The nearest markets with a price from the last week, any kind, for a market or state that has none. */
export function nearestLive(from: Spot, all: Market[], onion: Market['onion'], n = 5) {
  return all
    .flatMap((m) => {
      const there = spotOf(m)
      return there && m.onion === onion && m.daysOld <= FRESH_DAYS ? [{ market: m, km: Math.round(kmBetween(from, there)) }] : []
    })
    .sort((a, b) => a.km - b.km)
    .slice(0, n)
}

export type Trip = { bags: number; perKm: number }
export type Better = { market: Market; km: number; gain: number }

/** Nearby markets of the same kind and onion with a better price, best after paying for a return trip. */
export function betterNearby(from: Market, all: Market[], role: Role, trip: Trip): Better[] {
  const here = spotOf(from)
  if (!here) return []
  return all
    .flatMap((m) => {
      const there = spotOf(m)
      const diff = (m.price - from.price) * (role === 'sell' ? 1 : -1)
      if (!there || diff <= 0 || m.place === from.place || m.kind !== from.kind || m.onion !== from.onion || m.daysOld > FRESH_DAYS) return []
      const km = Math.round(kmBetween(here, there))
      return km > REACH_KM[from.kind] ? [] : [{ market: m, km, gain: diff * trip.bags - 2 * km * trip.perKm }]
    })
    .sort((a, b) => b.gain - a.gain)
}

/** The market to open first: fresh, with something to say. Tamil Nadu first, because most of our markets are there. */
export function storyMarket(index: Index, state?: string) {
  const trip = { bags: 2, perKm: 25 }
  const points = (m: Market) =>
    (m.daysOld <= 3 ? 5 : m.daysOld <= FRESH_DAYS ? 2 : 0) +
    (m.flag === 'look' ? 4 : m.flag === 'repeat' || m.flag === 'stale' ? 3 : m.flag === 'normal' ? 1 : 0) +
    (verdictOf(m) === 'low' ? 3 : 0) +
    // A market whose own past says something clear about waiting makes the best first example.
    (m.next?.kind === 'low' && m.next.from === 'market' && m.next.n >= 8 && m.next.better / m.next.n >= 0.6 && (m.gapPct ?? 0) <= -15 ? 3 : 0) +
    (m.onion === 'big' ? 1 : 0) +
    (!state && m.state === 'TN' ? 4 : 0)
  const unusual = (m: Market) => Math.abs((m.gapPct ?? 0) - (m.usualGapPct ?? 0))
  const pool = index.markets.filter((m) => !state || m.state === state)
  const top = pool.map((m) => ({ m, p: points(m) })).sort((a, b) => b.p - a.p || unusual(b.m) - unusual(a.m)).slice(0, 25)
  return (top.find((x) => x.p === top[0].p && (betterNearby(x.m, index.markets, 'sell', trip)[0]?.gain ?? 0) > 0) ?? top[0])?.m
}
