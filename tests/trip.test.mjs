// What a seller takes home from each market (web/src/trip.ts): every sum by hand, also when nothing is left.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { goTogether, inHand, kmBetween, lowestPrice, NO_EXTRAS, ODD, oddPrice, ROAD, roadKm, TRUCK_BAGS, vehicle, worth } from '../web/src/trip.ts'

const trip = (x) => ({ bags: 10, perKm: 25, ...NO_EXTRAS, ...x })
const stop = (name, price, km, t) => ({ market: name, price, date: '2026-12-26', km, hand: inHand(price, km, t), floor: lowestPrice(km, t), odd: false })

test('10 bags at ₹1,200, 40 km away: the sale less the vehicle there and back', () => {
  assert.equal(inHand(1200, 40, trip()), 10 * 1200 - 2 * 40 * 25)
  assert.equal(inHand(1200, 0, trip()), 12000)
})

test('every cost counts once: per bag, share of the sale, whole trip', () => {
  // 12,000 less 8% (960), 20 + 5 a bag (250), the vehicle (2,000) and 300 for toll and food
  assert.equal(inHand(1200, 40, trip({ commission: 8, loading: 20, weighing: 5, other: 300 })), 12000 - 960 - 250 - 2000 - 300)
})

test('a load that brings nothing home: ₹100 a bag, 12 bags, all of it eaten by costs', () => {
  const t = trip({ bags: 12, loading: 20, weighing: 5 })
  assert.equal(inHand(100, 18, t), 0)
  assert.ok(inHand(100, 19, t) < 0, 'one km more and the farmer pays to sell')
  assert.equal(lowestPrice(18, t), 100)
})

test('at the lowest price that pays exactly nothing is left, whatever the costs', () => {
  for (const t of [trip(), trip({ bags: 2 }), trip({ bags: 0.5, commission: 6.5 }), trip({ bags: 30, loading: 18, weighing: 4, commission: 10, other: 750 })])
    for (const km of [0, 7, 60, 260]) {
      const floor = lowestPrice(km, t)
      assert.equal(Math.abs(inHand(floor, km, t)), 0)
      assert.ok(inHand(floor + 10, km, t) > 0)
    }
})

test('no load, or everything lost in commission: no price is called good enough', () => {
  assert.equal(lowestPrice(10, trip({ bags: 0 })), null)
  assert.equal(lowestPrice(10, trip({ commission: 100 })), null)
})

test('going together: the smallest load that is worth it, not one bag fewer', () => {
  const t = trip({ bags: 2 })
  const near = stop('near', 1200, 0, t) // 2,400 in hand
  const far = stop('far', 2600, 90, t) // sells for 5,200, the vehicle takes 4,500: 700 in hand
  assert.deepEqual([near.hand, far.hand], [2400, 700])
  // Shared by 3 bags the seller's part is 3,000 and 2,200 is left: still worse. By 4 it is 2,250 and 2,950 is left.
  assert.deepEqual(goTogether([near, far], t), { stop: far, total: 4, part: 2250, hand: 2950, more: 550 })
})

test('going together helps when every trip alone loses money', () => {
  const t = trip({ bags: 2 })
  const only = stop('only', 1000, 60, t)
  assert.equal(only.hand, -1000)
  const x = goTogether([only], t)
  assert.equal(x.total, 4) // 2,000 less 100 leaves 1,900 for the vehicle; it costs 3,000 for 2 bags, 1,500 as half of 4
  assert.deepEqual([x.part, x.hand, x.more], [1500, 500, 500])
})

test('no advice to share when alone is best, one truck is not enough, or nothing is loaded', () => {
  const t = trip()
  assert.equal(goTogether([stop('here', 2000, 0, t), stop('cheaper', 1500, 30, t)], t), null)
  const small = trip({ bags: 1 })
  assert.equal(goTogether([stop('here', 2000, 0, small), stop('far', 2150, 200, small)], small), null, `would need more than ${TRUCK_BAGS} bags`)
  assert.equal(goTogether([], t), null)
  assert.equal(goTogether([stop('here', 2000, 10, trip({ bags: 0 }))], trip({ bags: 0 })), null)
})

test('a small gain on a big sale is not worth asking the neighbours for', () => {
  const t = trip()
  const far = stop('far', 2600, 52, t) // 23,400 in hand; one more bag would bring only 236 more
  assert.equal(far.hand, 23400)
  // 5% more is 1,170, so 1,430 may go to the vehicle, which costs 2,600: 10 bags of 19 pay 1,368
  assert.deepEqual(goTogether([far], t), { stop: far, total: 19, part: 1368, hand: 24632, more: 1232 })
})

test('over many loads and prices: a shared trip is always worth it, and one bag fewer never is', () => {
  let tried = 0
  for (const bags of [1, 2, 3, 5, 8])
    for (const price of [900, 1300, 2100, 3400])
      for (const km of [20, 65, 130, 250]) {
        const t = trip({ bags, loading: 12, commission: 4, other: 60 })
        const all = [stop('here', 1000, 0, t), stop('there', price, km, t)]
        const x = goTogether(all, t)
        if (!x) continue
        tried++
        const alone = Math.max(0, ...all.map((s) => s.hand))
        const shared = (total) => price * 0.96 * bags - 12 * bags - 60 - (vehicle(km, t) * bags) / total
        assert.ok(x.total > bags && x.total <= TRUCK_BAGS)
        assert.ok(shared(x.total) - alone >= worth(alone) - 1)
        assert.ok(shared(x.total - 1) - alone < worth(alone) + 1)
      }
  assert.ok(tried > 10, `only ${tried} cases`)
})

test('a price too good to be true is not what the advice rests on', () => {
  // Kalyan, December 2026: 4,900 sent again sixteen times, neighbours at 1,600, usually 25% above them.
  const kalyan = { price: 4900, near: 1600, usualGapPct: 25, flag: 'repeat' }
  assert.equal(oddPrice(kalyan, 4900, 'sell'), true)
  assert.equal(oddPrice({ ...kalyan, flag: 'normal' }, 4900, 'sell'), true, 'also without the repeat mark: 2.45 times its usual place')
  assert.equal(oddPrice(kalyan, 2200, 'sell'), false, 'a new, likely price clears it')
  const plain = { price: 1500, near: 1000, usualGapPct: null, flag: 'normal' }
  assert.equal(oddPrice(plain, 1500, 'sell'), false)
  assert.equal(oddPrice(plain, 1501, 'sell'), true)
  assert.equal(oddPrice(plain, 600, 'sell'), false, 'a low price does not lure a seller')
  assert.equal(oddPrice(plain, 600, 'buy'), true, 'but it does lure a buyer')
  assert.equal(oddPrice({ price: 1500, near: null, flag: 'normal' }, 9000, 'sell'), false, 'no neighbours: nothing to compare with')
  const t = trip({ bags: 2 })
  const near = stop('near', 1200, 0, t)
  assert.equal(goTogether([near, { ...stop('far', 2600, 90, t), odd: true }], t), null, 'no truck is shared for it')
  const past = JSON.parse(readFileSync(new URL('../artifacts/odd_prices.json', import.meta.url), 'utf8'))
  assert.equal(past.limit, ODD)
  assert.ok(past.odd.fell > 5 * past.ordinary.fell, 'such prices really vanish more often')
})

test('road distance: a straight line made longer by what we measured between our markets', () => {
  const lasalgaon = { lat: 20.149, lon: 74.239 }
  const pune = { lat: 18.489, lon: 73.868 }
  assert.ok(Math.abs(kmBetween(lasalgaon, pune) - 188.6) < 1)
  assert.equal(roadKm(lasalgaon, pune), Math.round(kmBetween(lasalgaon, pune) * ROAD))
  const measured = JSON.parse(readFileSync(new URL('../artifacts/road_factor.json', import.meta.url), 'utf8'))
  assert.ok(measured.pairs >= 500)
  assert.equal(ROAD, Math.round(measured.median * 100) / 100)
})
