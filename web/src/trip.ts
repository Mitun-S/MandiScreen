// What a seller takes home from each market, worked out on the phone. No imports from the browser, so tests/trip.test.mjs can run it alone.

export type Spot = { lat: number; lon: number }

export function kmBetween(a: Spot, b: Spot) {
  const rad = Math.PI / 180
  const h = Math.sin(((b.lat - a.lat) * rad) / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(((b.lon - a.lon) * rad) / 2) ** 2
  return 12742 * Math.asin(Math.sqrt(h))
}

/** Roads are longer than a straight line: the middle of the real road distances between our markets (pipeline/road_factor.py). */
export const ROAD = 1.25
export const roadKm = (a: Spot, b: Spot) => Math.round(kmBetween(a, b) * ROAD)

/**
 * What a trip costs. bags: 100 kg each (a buyer's 25 kg is 0.25). perKm: the vehicle. loading and weighing: rupees a bag.
 * commission: % of the sale. other: rupees for the whole trip (toll, bags, food).
 */
export type Trip = { bags: number; perKm: number; loading: number; weighing: number; commission: number; other: number }
export const NO_EXTRAS = { loading: 0, weighing: 0, commission: 0, other: 0 }

/** The most bags one mid-size truck carries. Above that the cost per km would no longer be the same. */
export const TRUCK_BAGS = 50
/** Going together must leave this much more in hand, or it is not worth asking the neighbours: a twentieth, and never under 100 rupees. */
export const worth = (alone: number) => Math.max(100, alone / 20)

/** What one bag leaves after commission, loading and weighing. */
const perBag = (price: number, t: Trip) => price * (1 - t.commission / 100) - t.loading - t.weighing
export const vehicle = (km: number, t: Trip) => 2 * km * t.perKm

/** Rupees left in hand for the whole load; less than zero means the seller pays to sell. */
export const inHand = (price: number, km: number, t: Trip) => Math.round(perBag(price, t) * t.bags - vehicle(km, t) - t.other)

/** The price per 100 kg at which nothing is left in hand; null when no price could pay (no load, or all of it goes in commission). */
export function lowestPrice(km: number, t: Trip): number | null {
  const kept = 1 - t.commission / 100
  if (t.bags <= 0 || kept <= 0) return null
  return ((vehicle(km, t) + t.other) / t.bags + t.loading + t.weighing) / kept
}

/** Past prices this many times above a market's usual place were mostly gone at the next report far more often (pipeline/odd_prices.py). */
export const ODD = 1.5
type Known = { price: number; near?: number | null; usualGapPct?: number | null; flag: string }
/**
 * A price nobody should travel for without a call: the same one sent again and again, or far better than this market's
 * usual place among its neighbours. For a seller that is far too high, for a buyer far too low.
 */
export function oddPrice(m: Known, price: number, role: 'sell' | 'buy') {
  if ((m.flag === 'repeat' || m.flag === 'stale') && price === m.price) return true
  if (!m.near) return false
  const times = price / (m.near * (1 + (m.usualGapPct ?? 0) / 100))
  return role === 'sell' ? times > ODD : times < 1 / ODD
}

export type Stop<M> = { market: M; price: number; date: string; km: number; hand: number; floor: number | null; /** see oddPrice */ odd: boolean }
export type Shared<M> = { stop: Stop<M>; /** everybody's bags together */ total: number; /** the seller's own part of the vehicle, in rupees */ part: number; hand: number; more: number }

/**
 * The smallest shared load at which a better-paying market leaves the seller clearly more than their best trip alone (worth).
 * Odd prices are left out. The vehicle is shared by bags; every other cost stays the seller's own. null when alone is best, or one truck is not enough.
 */
export function goTogether<M>(all: Stop<M>[], t: Trip): Shared<M> | null {
  const stops = all.filter((s) => !s.odd)
  if (!stops.length || t.bags <= 0) return null
  const alone = Math.max(0, ...stops.map((s) => s.hand)) // staying at home leaves zero
  let best: Shared<M> | null = null
  for (const stop of stops) {
    const cost = vehicle(stop.km, t)
    const room = perBag(stop.price, t) * t.bags - t.other - alone - worth(alone) // what may go to the vehicle
    if (cost <= 0 || room <= 0) continue
    const total = Math.ceil((cost * t.bags) / room)
    if (total <= t.bags || total > TRUCK_BAGS) continue
    const part = Math.round((cost * t.bags) / total)
    const hand = Math.round(perBag(stop.price, t) * t.bags - part - t.other)
    if (!best || total < best.total || (total === best.total && hand > best.hand)) best = { stop, total, part, hand, more: hand - alone }
  }
  return best
}
