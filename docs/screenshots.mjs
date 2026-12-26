// Takes every picture in docs/img from the built app, so they can be renewed after a change:
//   cd web; npm run build; cd ..; node docs/screenshots.mjs          all pictures
//   node docs/screenshots.mjs home map                               only these
// Uses the Chrome or Edge on this computer. The clock is set to the newest price, so the same data gives the same picture.
import { mkdirSync, readFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { serve, start, stop } from '../tests/browser.mjs'

const root = resolve(import.meta.dirname, '..')
const dist = resolve(process.env.DIST ?? join(root, 'web/dist'))
const out = join(root, 'docs/img')
const asOf = Object.values(JSON.parse(readFileSync(join(dist, 'data/coverage.json'), 'utf8')).asOf).sort().at(-1)

const wide = { width: 1280, height: 900 }
const phone = { width: 375, height: 812 }
/** name: where, how wide, which language and role, and what to show: from the top of one element to the bottom of another. */
const PICTURES = {
  home: { at: '#/', size: wide, to: '.cards' },
  buyer: { at: '#/market/potato-ka-kolar', size: wide, role: 'buy', to: '.cards' },
  tomato: { at: '#/market/tomato-ka-kolar', size: wide, to: '.cards' },
  potato: { at: '#/market/potato-mh-rahata', size: wide, to: '.cards' },
  carrot: { at: '#/market/carrot-ts-bowenpally', size: wide, to: '.cards' },
  take: { at: '#/', size: wide, from: '.take', to: '.take' },
  bill: { at: '#/', size: wide, click: '#bill > button', fill: [1200, 1600, 1152, 192, 300, 120, 17000], from: '#bill', to: '#bill' },
  why: { at: '#/', size: wide, from: '.history', to: '.why', pad: 70 },
  map: { at: '#/map', size: wide, click: 'th:nth-child(3) button', height: 830 },
  watch: { at: '#/map/tomato', size: wide, click: '.tiles .stale', height: 760 },
  follow: { at: '#/', size: wide, follows: ['mh-lasalgaon', 'mh-akole', 'tomato-ka-kolar', 'potato-mh-rahata'], from: '.yours', to: '.yours' },
  case: { at: '#/market/mh-shrirampur', size: wide, from: '.case', to: '.case' },
  results: { at: '#/how', size: wide, from: '#crops', to: '#crops' },
  'phone-ta': { at: '#/', size: phone, lang: 'ta', height: 1300 },
  'phone-hi': { at: '#/market/potato-mh-rahata', size: phone, lang: 'hi', height: 1300 },
  'phone-te': { at: '#/tomato', size: phone, lang: 'te', role: 'buy', height: 1300 },
}

/** Markets as they were seven reports earlier, so the picture shows real changes. */
function seenBefore(ids) {
  const seen = ids.map((id) => {
    const { d, p } = JSON.parse(readFileSync(join(dist, `data/series/${id}.json`), 'utf8'))
    return [id, { price: p.at(-8), date: d.at(-8), flag: 'normal' }]
  })
  return JSON.stringify(Object.fromEntries(seen))
}

const wanted = process.argv.slice(2)
mkdirSync(out, { recursive: true })
const server = await serve(dist)
const browser = await start()
for (const [name, p] of Object.entries(PICTURES)) {
  if (wanted.length && !wanted.includes(name)) continue
  const context = await browser.newContext({ viewport: p.size, deviceScaleFactor: p.size === phone ? 2 : 1.5, serviceWorkers: 'block', locale: 'en-IN' })
  await context.addInitScript(([lang, role, follows]) => {
    localStorage.setItem('lang', lang)
    localStorage.setItem('role', role)
    if (follows) localStorage.setItem('follow', follows)
  }, [p.lang ?? 'en', p.role ?? 'sell', p.follows && seenBefore(p.follows)])
  const page = await context.newPage()
  await page.clock.setFixedTime(new Date(`${asOf}T12:00:00+05:30`))
  await page.goto(`http://127.0.0.1:${server.address().port}/${p.at}`)
  await page.waitForSelector(p.to ?? '.map svg .dot, .card .big')
  if (p.click) await page.click(p.click)
  if (p.fill) {
    const typed = page.locator(`${p.from} input:visible`)
    await typed.first().waitFor()
    for (const [i, n] of p.fill.entries()) await typed.nth(i).fill(String(n))
    await page.evaluate(() => document.activeElement.blur())
  }
  await page.evaluate(() => document.fonts.ready)
  await page.waitForTimeout(700)
  const clip = await page.evaluate(({ from, to, height, pad = 18 }) => {
    const box = (s) => document.querySelector(s).getBoundingClientRect()
    const top = from ? box(from).top + scrollY - pad : 0
    return { x: 0, y: Math.max(0, top), width: document.documentElement.clientWidth, height: height ?? box(to).bottom + scrollY - Math.max(0, top) + 18 }
  }, p)
  await page.screenshot({ path: join(out, `${name}.png`), clip, fullPage: true })
  console.log(`${name}.png  ${Math.round(clip.width)} x ${Math.round(clip.height)}`)
  await context.close()
}
await browser.close()
await stop(server)
