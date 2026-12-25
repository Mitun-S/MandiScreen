// web/scripts/today.ts (today's price for the static site, fetched at build time) follows the same rules as
// server/site.py /api/live: tests/test_site_server.py has the same cases.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { lastDay, newest, published, unlisted } from '../web/scripts/today.ts'

const row = (price, day, market = 'Kadur', commodity = 'Tomato', variety = 'Local') => ({ market, commodity, variety, arrival_date: day, modal_price: String(price) })
const tomatoes = published().find((p) => p.crop === 'tomato')
const kadur = tomatoes.markets.find((m) => m.id === 'tomato-ka-kadur')

test('every published crop and state is asked for, with the feed names', () => {
  const crops = published()
  assert.deepEqual(crops.map((c) => c.crop), ['onion', 'tomato', 'potato', 'carrot'])
  for (const c of crops) assert.equal(c.states.get('KA'), 'Karnataka')
  const jobs = crops.reduce((n, c) => n + c.states.size, 0)
  assert.equal(jobs, 24, '6 states x 4 crops')
})

test('newest price keeps only our market and the newest day', () => {
  const base = kadur.price
  const rows = [row(base, '18/12/2026'), row(base * 1.1, '20/12/2026'), row(base * 1.3, '20/12/2026'), row(base, '20/12/2026', 'Kadiri'),
    row(base, '20/12/2026', 'Kadur', 'Potato'), row(base * 3, '21/12/2026')] // three times the price: a typing error, ignored
  assert.deepEqual(newest(rows, kadur, 'Tomato'), { price: Math.round(base * 1.2), date: '2026-12-20' })
  assert.equal(newest([row(base, '20/12/2026', 'Kadiri')], kadur, 'Tomato'), null)
  assert.equal(newest([row('', '20/12/2026')], kadur, 'Tomato'), null, 'a blank price is no price')
})

test('Kerala onion: small onion rows only for small-onion markets', () => {
  const onion = published().find((p) => p.crop === 'onion')
  const small = onion.markets.find((m) => m.state === 'KL' && m.onion === 'small')
  if (!small) return
  const name = small.name
  assert.equal(newest([row(small.price, '21/12/2026', name, 'Onion', 'Big')], small, 'Onion'), null)
  assert.deepEqual(newest([row(small.price, '21/12/2026', name, 'Onion', 'Small')], small, 'Onion'), { price: Math.round(small.price), date: '2026-12-21' })
})

test('a market the feed names and we do not list is reported, under its current name', () => {
  const places = new Set(tomatoes.markets.map((m) => m.place))
  assert.deepEqual(unlisted([row(1, '20/12/2026'), row(1, '20/12/2026', 'Kadur APMC'), row(1, '20/12/2026', 'Newtown APMC '), row(1, '20/12/2026', 'Newtown APMC'), row(1, '20/12/2026', 'Greentown', 'Tomato Green')], 'KA', places, 'Tomato'), ['Newtown APMC'])
  assert.deepEqual(unlisted([row(1, '20/12/2026', 'Mulabagilu')], 'KA', places, 'Tomato'), [], 'Mulabagilu is Mulbagal')
})

test('a market whose history has ended is still asked for, and its old price is only a loose guide', () => {
  const gone = tomatoes.markets.find((m) => m.stopped)
  assert.ok(gone && kadur && !kadur.stopped)
  const now = (times) => newest([row(gone.price * times, '20/12/2026', gone.place.slice(3))], { ...gone }, 'Tomato')
  assert.deepEqual(now(3), { price: Math.round(gone.price * 3), date: '2026-12-20' })
  assert.equal(now(10), null, 'ten times the old price is a typing error')
})

test('the key is read from the build environment only, never written into the site', () => {
  const src = readFileSync(new URL('../web/scripts/today.ts', import.meta.url), 'utf8')
  assert.match(src, /process\.env\.DATA_GOV_KEY/)
  assert.doesNotMatch(src, /579b464db66ec23bdd/, 'no shared sample key')
  assert.doesNotMatch(src.slice(src.indexOf('const result')), /result\.[a-z]+ = key|key:/, 'the key is not stored in today.json')
})

test('Cloudflare functions: own key only, and a health answer in the server shape', () => {
  const live = readFileSync(new URL('../web/functions/api/live.ts', import.meta.url), 'utf8')
  assert.doesNotMatch(live, /579b464db66ec23bdd|SAMPLE_KEY/, 'never the shared sample key')
  assert.match(live, /if \(!env\.DATA_GOV_KEY\?\.trim\(\)\) return reply\(\{ price: null, unavailable: true \}/)
  const health = readFileSync(new URL('../web/functions/api/health.ts', import.meta.url), 'utf8')
  for (const field of ['livePrices', 'votes', "'no-store'"]) assert.ok(health.includes(field), field)
  const wrangler = readFileSync(new URL('../web/wrangler.toml', import.meta.url), 'utf8')
  assert.doesNotMatch(wrangler, /^\s*id\s*=\s*"34593448/m, "not bound to the original team's KV namespace")
})

test('the newest day of an unlisted market is found, whatever the order', () => {
  const row = (market, arrival_date) => ({ market, arrival_date })
  const rows = [row('Melur ', '02/01/2026'), row('Melur ', '24/12/2025'), row('Other', '05/06/2026')]
  assert.equal(lastDay(rows, 'Melur'), '2026-01-02')
  assert.equal(lastDay(rows, 'Nowhere'), '')
})
