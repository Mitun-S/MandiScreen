export type Flag = 'look' | 'normal' | 'weak'

export type Mandi = {
  id: string
  name: string
  district: string
  place: { lat: number; lon: number; exact: boolean } | null
  price: number
  low: number
  high: number
  date: string
  daysOld: number
  typical: number | null
  gapPct: number | null
  /** This mandi's usual gap, and the share of earlier days when it compared better than today. */
  usualGapPct?: number
  betterDays?: number
  flag: Flag
  score: number | null
  reasons: string[]
  block?: { from: string; to: string }
  past?: { from: string; to: string; level: number; moves: number; usualMoves: number; repeats: number; why: 'steady' | 'still' }[]
  quality: {
    label: 'ok' | 'weak'
    days: number
    first: string
    last: string
    longestGapDays: number
    midpointShare: number
    flatShare: number
    unchangedShare: number
    sourceNames: string[]
  }
}

export type Snapshot = {
  asOf: string
  state: string
  crop: string
  cutOff: number
  reportsPerBlock: number
  source: { name: string; url: string; licence: string }
  data: {
    rawRows: number
    goodRows: number
    duplicateRows: number
    rejectedRows: number
    rejectedByReason: Record<string, number>
    rawNames: number
    mandis: number
    firstDate: string
    lastDate: string
  }
  mandis: Mandi[]
}

export type Series = { d: string[]; p: number[]; t: (number | null)[] }

type Cell = { rate: number; low: number; high: number }
export type Validation = {
  note: string
  mandis: number
  unseen: boolean
  blocks: number
  reportsPerBlock: number
  priceDrop: number
  screens: { id: string; name: string; trend: Record<string, Cell>; fixed: Record<string, Cell>; lazy: Cell; real: Cell }[]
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

export const FLAG_TEXT: Record<Flag, string> = {
  look: 'Worth a closer look',
  normal: 'Normal',
  weak: 'Data too weak to judge',
}

export const rupees = (n: number) => `₹${n.toLocaleString('en-IN')}`

export function day(iso: string, withYear = true) {
  return new Date(`${iso}T00:00:00`).toLocaleDateString('en-IN', {
    day: 'numeric',
    month: 'short',
    ...(withYear ? { year: 'numeric' } : {}),
  })
}

/** "12% below" / "4% above" / "about the same as" */
export function gapWords(pct: number) {
  const n = Math.round(Math.abs(pct))
  return n === 0 ? 'About the same as' : `${n}% ${pct > 0 ? 'above' : 'below'}`
}

function km(a: { lat: number; lon: number }, b: { lat: number; lon: number }) {
  const rad = Math.PI / 180
  const h =
    Math.sin(((b.lat - a.lat) * rad) / 2) ** 2 +
    Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(((b.lon - a.lon) * rad) / 2) ** 2
  return 12742 * Math.asin(Math.sqrt(h))
}

export const REACH_KM = 150
export const FRESH_DAYS = 7

/** Mandis within reach that reported a higher price in the last week. */
export function betterNearby(from: Mandi, all: Mandi[]) {
  if (!from.place) return []
  return all
    .filter((m) => m.id !== from.id && m.place && m.daysOld <= FRESH_DAYS && m.price > from.price)
    .map((m) => ({ mandi: m, km: Math.round(km(from.place!, m.place!)) }))
    .filter((x) => x.km <= REACH_KM)
    .sort((a, b) => b.mandi.price - a.mandi.price)
    .slice(0, 3)
}
