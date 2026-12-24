// Made by server/ts_types.py from the server's OpenAPI document. Do not edit: run  python -m server.ts_types

export type Arrivals = {
  t: number
  date: string
  usual?: number
}

export type Clues = {
  gap: [number, number]
  moves: [number, number]
  same: [number, number]
  level: [number, number]
}

export type CropEvaluation = {
  crop: 'onion' | 'tomato' | 'potato' | 'carrot'
  trained: string
  tested: string
  blocks: number
  trainBlocks: number
  markets: number
  macroF1: Rate
  ringsFound: Rate
  flagsRight: Rate
  auprc: number
  mcc: number
  ece: number
  realFlagged: number
  abstain: number
  byState: StateResult[]
  thin: ('TN' | 'KL' | 'KA' | 'AP' | 'TS' | 'MH')[]
  ringsNeverSeen: Record<string, Rate>
}

export type CropInfo = {
  id: 'onion' | 'tomato' | 'potato' | 'carrot'
  asOf: string
  markets: number
  judged: number
  stopped: number
  states: ('TN' | 'KL' | 'KA' | 'AP' | 'TS' | 'MH')[]
}

export type Crops = {
  crops: CropInfo[]
}

export type Explain = {
  id: string
  crop: 'onion' | 'tomato' | 'potato' | 'carrot'
  to: string
  score: number
  limits: Limits
  band: 'look' | 'borderline' | 'normal'
  flag: 'look' | 'repeat' | 'normal'
  quiet: number
  guards: ('above_peers' | 'thin_state' | 'variety_mismatch')[]
  clues: Clues
  top: Weight[]
  model: string
}

export type Health = {
  ok: boolean
  markets: number
  asOf: Record<string, string>
  models: ModelInfo[]
  livePrices: boolean
  votes: boolean
}

export type Limits = {
  border: number
  look: number
}

export type LivePrice = {
  price: number | null
  date?: string
  unavailable?: boolean
}

export type Market = {
  id: string
  place: string
  name: string
  state: 'TN' | 'KL' | 'KA' | 'AP' | 'TS' | 'MH'
  district: string
  kind: 'wholesale' | 'farmers'
  onion: 'big' | 'small' | 'tomato' | 'potato' | 'carrot'
  price: number
  low: number
  high: number
  date: string
  daysOld: number
  flag: 'look' | 'repeat' | 'stale' | 'normal' | 'weak'
  why: string[]
  days: number
  first: string
  local?: string
  districtLocal?: string
  label?: string
  lat?: number
  lon?: number
  exact?: boolean
  near?: number
  nearCount?: number
  nearKm?: number
  gapPct?: number
  usualGapPct?: number
  rank?: number
  quiet?: number
  repeats?: number
  sameFor?: number
  drift?: number
  rain14?: number
  arrivals?: Arrivals
  next?: Next
  need?: number
  clues?: Clues
  guards?: ('above_peers' | 'thin_state' | 'variety_mismatch')[]
  borderline?: boolean
  block?: Span
  past?: Span[]
}

export type MarketPage = {
  crop: 'onion' | 'tomato' | 'potato' | 'carrot'
  asOf: string
  total: number
  cursor: string | null
  markets: Market[]
}

export type ModelInfo = {
  crop: 'onion' | 'tomato' | 'potato' | 'carrot'
  sha256: string
  markets: number
  inStep: boolean
}

export type Next = {
  kind: 'low' | 'high'
  n: number
  better: number
  median: number
  from: 'market' | 'state'
}

export type Problem = {
  title: string
  status: number
  detail: string
  type?: string
  errors?: string[]
}

export type Rate = {
  v: number
  lo: number
  hi: number
}

/** Your own prices to check. At least 25 days, oldest first. The model compares the last 25 with the market's own past, so send at least 125 days, or name the published market they come from and its history is used. */
export type Screen = {
  crop: 'carrot' | 'onion' | 'potato' | 'tomato'
  state: 'AP' | 'KA' | 'KL' | 'MH' | 'TN' | 'TS'
  dates: string[]
  prices: number[]
  nearby: number[]
  market?: string | null
}

export type ScreenResult = {
  crop: 'onion' | 'tomato' | 'potato' | 'carrot'
  state: 'TN' | 'KL' | 'KA' | 'AP' | 'TS' | 'MH'
  flag: 'look' | 'repeat' | 'normal' | 'weak'
  days: number
  need: number
  band?: 'look' | 'borderline' | 'normal' | null
  quiet?: number | null
  why?: string[]
  guards?: ('above_peers' | 'thin_state' | 'variety_mismatch')[]
  clues?: Clues | null
  top?: Weight[]
}

export type Series = {
  d: string[]
  p: number[]
  n: (number | null)[]
}

export type Span = {
  from: string
  to: string
}

export type StateResult = {
  state: 'TN' | 'KL' | 'KA' | 'AP' | 'TS' | 'MH'
  markets: number
  ringsFound: number
}

export type Vote = {
  market: string
  useful: boolean
}

export type VoteCounted = {
  ok: boolean
  counted: boolean
}

export type VoteTotals = {
  yes: number
  no: number
  markets: number
  since: string | null
}

export type Weight = {
  feature: string
  value: number
  weight: number
}
