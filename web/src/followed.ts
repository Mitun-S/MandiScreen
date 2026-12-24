import type { Flag, Market } from './data'

/** What a followed market looked like when it was last opened on this phone. Nothing about it leaves the phone,
 *  unless notifications are switched on (Follow.tsx). */
export type Seen = { price: number; date: string; flag: Flag }
export type Followed = Record<string, Seen>
export type News = { kind: 'look' | 'cleared' | 'stopped' | 'same' } | { kind: 'price'; was: number; change: number }

const KEY = 'follow'
/** As many as the server takes for one phone (server/schema.py, Subscription). */
export const MOST = 50

function read(): Followed {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(KEY) ?? '{}')
    return saved && typeof saved === 'object' && !Array.isArray(saved) ? (saved as Followed) : {}
  } catch {
    return {} // private browsing, or a damaged entry
  }
}

let now: Followed | null = null
const listeners = new Set<() => void>()
export const followed = () => (now ??= read())
export const onChange = (tell: () => void) => {
  listeners.add(tell)
  return () => void listeners.delete(tell)
}
function save(next: Followed) {
  now = next
  try {
    localStorage.setItem(KEY, JSON.stringify(next))
  } catch {
    // Private browsing: it holds until the page is closed.
  }
  listeners.forEach((tell) => tell())
}

const seen = (m: Market): Seen => ({ price: m.price, date: m.date, flag: m.flag })
export const follow = (m: Market) => save({ ...followed(), [m.id]: seen(m) })
export const unfollow = (id: string) => save(Object.fromEntries(Object.entries(followed()).filter(([k]) => k !== id)))
/** The market's page is open, so whatever changed has now been read. */
export function markSeen(m: Market) {
  const old = followed()[m.id]
  if (old && (old.price !== m.price || old.date !== m.date || old.flag !== m.flag)) follow(m)
}

/** The one thing worth saying about a followed market. A changed verdict comes before a changed price. */
export function newsOf(was: Seen, m: Pick<Market, 'price' | 'date' | 'flag'> | undefined): News {
  if (!m) return { kind: 'stopped' }
  if (m.flag === 'look' && was.flag !== 'look') return { kind: 'look' }
  if (m.flag === 'normal' && was.flag === 'look') return { kind: 'cleared' }
  if (m.date > was.date && m.price !== was.price) return { kind: 'price', was: was.price, change: Math.round((m.price / was.price - 1) * 100) }
  return { kind: 'same' }
}
