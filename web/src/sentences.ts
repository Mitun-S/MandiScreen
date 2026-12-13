import { useWords, type Key } from './i18n'
import type { Flag, Market, Verdict } from './data'

export const VERDICT: Record<Verdict, Key> = { low: 'verdict.low', fair: 'verdict.fair', high: 'verdict.high', unknown: 'verdict.unknown' }
const FLAG: Record<Flag, Key> = { look: 'quiet.look', repeat: 'quiet.repeat', stale: 'board.old', normal: 'quiet.normal', weak: 'quiet.weak' }
/** Wholesale prices are judged for rings. Farmers' markets post an official price, so there we only ask if it is up to date. */
export const flagKey = (kind: Market['kind'], flag: Flag): Key => (kind === 'farmers' && flag === 'normal' ? 'board.ok' : FLAG[flag])
export const questionKey = (m: Market): Key => (m.kind === 'farmers' ? 'q2.board' : 'q2')

export const rainKey = (mm: number): Key => (mm >= 100 ? 'check.rain.heavy' : mm >= 10 ? 'check.rain.some' : 'check.rain.none')

/** Was supply big, small or normal? Both extremes are an innocent reason for an unusual price. */
export function arrivalsKey(m: Market): Key {
  if (!m.arrivals) return 'check.arrivals'
  const { t, usual } = m.arrivals
  if (!usual) return 'check.arrivals.only'
  return t >= usual * 1.5 ? 'check.arrivals.high' : t <= usual * 0.5 ? 'check.arrivals.low' : 'check.arrivals.same'
}

const STATE_LANG: Record<string, string> = { TN: 'ta', KL: 'ml', KA: 'kn', AP: 'te', TS: 'te', MH: 'mr' }
/** Can someone reading this language read the state's own names? Hindi and Marathi share a script. */
const readsLocal = (lang: string, state: string) => STATE_LANG[state] === lang || (lang === 'hi' && STATE_LANG[state] === 'mr')

/** A market's name in the reader's script when we have it, with the other name beside it. */
export function useNames() {
  const { lang } = useWords()
  return (m: Market) => (m.local && readsLocal(lang, m.state) ? { main: m.local, other: m.name } : { main: m.name, other: m.local })
}

/** What kind of market, its district and its state, in the reader's words. */
export function useWhere() {
  const { t, lang } = useWords()
  const district = (m: Market) => (m.districtLocal && readsLocal(lang, m.state) ? m.districtLocal : m.district)
  return {
    district,
    kind: (m: Market) => (lang === 'en' && m.label) || t(`kind.${m.kind}`),
    full: (m: Market) => `${district(m)}, ${t(`state.${m.state}` as Key)}`,
  }
}

/** "38% below nearby markets" */
export function useGapText() {
  const { t } = useWords()
  return (m: Market) => {
    const gap = Math.round(m.gapPct ?? 0)
    return gap ? t(gap < 0 ? 'price.below' : 'price.above', { n: Math.abs(gap) }) : t('price.same')
  }
}

/** The meter in words: how quiet a wholesale price is, or how far nearby boards have moved on without this one. */
export function usePatternText() {
  const { t } = useWords()
  return (m: Market) => {
    if (m.kind === 'farmers') return m.flag === 'weak' ? null : m.drift == null ? t((m.sameFor ?? 0) < 4 ? 'board.fresh' : 'board.inline') : t('board.meter', { n: Math.round(Math.abs(m.drift)) })
    return m.quiet == null ? null : t('quiet.meter', { n: Math.round(m.quiet) })
  }
}

/** Plain sentences for why a market was or was not flagged, strongest first. */
export function useReasons() {
  const { t, day } = useWords()
  return (m: Market) =>
    m.why.map((w) => {
      if (w === 'repeat') return t('why.repeat', { n: m.repeats ?? 0 })
      if (w === 'same') return t('why.same', { n: m.sameFor ?? 0 })
      if (w === 'up' || w === 'down') return t(`why.${w}`, { n: Math.round(Math.abs(m.drift ?? 0)) })
      if (w === 'days') return t('why.days', { n: m.days, need: m.need ?? 0 })
      if (w === 'stopped') return t('why.stopped', { date: day(m.date) })
      return t(`why.${w}`)
    })
}
