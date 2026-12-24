// The built app in a real browser (installed Chrome or Edge): every crop and state on a phone and a desktop, all seven
// languages, keyboard only, and with the server switched off.
//   node --test tests/app.browser.mjs            tests web/dist (run "npm run build" in web/ first)
//   DIST=some/folder node --test tests/app.browser.mjs
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { readFile } from 'node:fs/promises'
import { createServer } from 'node:http'
import { createRequire } from 'node:module'
import { extname, join, resolve } from 'node:path'
import { after, before, describe, test } from 'node:test'

const root = resolve(import.meta.dirname, '..')
const dist = resolve(process.env.DIST ?? join(root, 'web/dist'))
const { chromium } = createRequire(join(root, 'web/package.json'))('playwright-core')
const words = (lang) => JSON.parse(readFileSync(join(root, `web/src/i18n/${lang}.json`), 'utf8'))
const data = (path) => JSON.parse(readFileSync(join(dist, 'data', path), 'utf8'))
const LANGS = ['en', 'ta', 'hi', 'mr', 'te', 'kn', 'ml']
const STATES = ['TN', 'KL', 'KA', 'AP', 'TS', 'MH']
const CROPS = { onion: data('index.json'), tomato: data('crops/tomato.json'), potato: data('crops/potato.json'), carrot: data('crops/carrot.json') }
const SIZES = { phone: { width: 375, height: 812 }, desktop: { width: 1366, height: 850 } }
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.woff2': 'font/woff2', '.png': 'image/png', '.webmanifest': 'application/manifest+json' }

/** The site as plain files, plus the health answer a server gives when both of its extras are off. */
const serve = () =>
  new Promise((done) => {
    const server = createServer(async (req, res) => {
      const path = new URL(req.url, 'http://x').pathname
      if (path === '/api/health') return res.writeHead(200, { 'content-type': 'application/json' }).end('{"livePrices":false,"votes":false}')
      if (path === '/data/today.json') return res.writeHead(200, { 'content-type': 'application/json' }).end('{"markets":{}}')
      try {
        const file = join(dist, path === '/' ? 'index.html' : path)
        const body = await readFile(file)
        // The live host adds "vary: Origin" to every file; without care, saved code is then refused offline.
        res.writeHead(200, { 'content-type': TYPES[extname(file)] ?? 'application/octet-stream', vary: 'Origin' }).end(body)
      } catch {
        res.writeHead(404).end()
      }
    }).listen(0, '127.0.0.1', () => done(server))
  })
const stop = (server) =>
  new Promise((done) => {
    server.close(done)
    server.closeAllConnections()
  })
const start = async () => {
  for (const channel of ['chrome', 'msedge']) {
    try {
      return await chromium.launch({ channel })
    } catch (e) {
      if (channel === 'msedge') throw e
    }
  }
}

let server, browser, home
before(async () => {
  server = await serve()
  home = `http://127.0.0.1:${server.address().port}/`
  browser = await start()
})
after(async () => {
  await browser?.close()
  await stop(server)
})

async function open(size, { lang = 'en', role = 'sell', workers = 'block' } = {}) {
  const context = await browser.newContext({ viewport: SIZES[size], serviceWorkers: workers, locale: 'en-IN' })
  await context.addInitScript(([l, r]) => {
    localStorage.setItem('lang', l)
    localStorage.setItem('role', r)
  }, [lang, role])
  const page = await context.newPage()
  page.setDefaultTimeout(10000)
  const errors = []
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  page.on('pageerror', (e) => errors.push(String(e)))
  return { context, page, errors }
}
const go = async (page, hash, wait) => {
  await page.goto(`${home}${hash}`)
  await page.waitForSelector(wait)
}
/** Nothing may stick out sideways: on a phone that makes the whole page slide. */
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
const shownMarket = (page) => page.evaluate(() => decodeURIComponent(location.hash.split('/')[2] ?? ''))

describe('every crop and state', { concurrency: 2 }, () => {
  for (const size of Object.keys(SIZES))
    test(size, async () => {
      const { context, page, errors } = await open(size)
      for (const [crop, index] of Object.entries(CROPS)) {
        await go(page, `#/${crop}`, '.card .big')
        for (const state of STATES) {
          await page.selectOption('.state select', state)
          const at = `${crop} ${state} ${size}`
          const here = index.markets.filter((m) => m.state === state)
          if (!here.length) {
            await page.waitForSelector('.state-note .better a')
            continue
          }
          await page.waitForFunction((s) => location.hash.includes(`-${s}-`) || location.hash.includes(`/${s}-`), state.toLowerCase())
          const m = here.find((x) => x.id === decodeURIComponent(page.url().split('/').pop()))
          assert.ok(m, `${at}: opens a market with a recent price`)
          if (here.some((x) => x.quiet != null && x.date >= m.date)) assert.ok(m.quiet != null, `${at}: opens a market the AI has judged, not ${m.id}`)
          await page.waitForSelector('.market h2')
          const text = await page.innerText('main')
          assert.match(text, /per kilo/, at)
          for (const s of [m.near != null && 'Nearby price', 'Price history', m.flag !== 'weak' && 'Why this answer']) if (s) assert.ok(text.includes(s), `${at}: "${s}" is missing`)
          assert.ok((await sideways(page)) <= 0, `${at}: sticks out sideways`)
        }
      }
      assert.deepEqual(errors, [])
      await context.close()
    })
})

describe('opening page', () => {
  test('each crop opens on a wholesale market the AI has judged, not on a flagged one', async () => {
    const { context, page } = await open('desktop')
    for (const [crop, index] of Object.entries(CROPS)) {
      await go(page, `#/${crop}`, '.card .big')
      const title = await page.innerText('.market h2')
      const found = index.markets.filter((m) => title.startsWith(m.name) && m.kind === 'wholesale' && m.quiet != null)
      assert.ok(found.length, `${crop}: ${title}`)
      assert.ok(found.some((m) => m.flag !== 'look'), `${crop}: ${title}`)
    }
    await context.close()
  })

  test('a buyer gets other answers than a seller', async () => {
    const { context, page } = await open('phone', { role: 'buy' })
    const keep = { onion: /Onions keep for weeks/, tomato: /Tomatoes keep only a few days/, potato: /Potatoes keep for weeks/, carrot: /Carrots keep only a few days/ }
    for (const crop of Object.keys(CROPS)) {
      await go(page, `#/${crop}`, '.card .big')
      const text = await page.innerText('main')
      for (const s of [/Is the price high\?/, /Stock up or wait\?/, /Where is it cheapest\?/, keep[crop]]) assert.match(text, s, crop)
      assert.doesNotMatch(text, /Sell today or wait/)
    }
    // Buying more spreads the transport: the price per kilo with transport can only fall.
    const landed = async () => (await page.innerText('main')).match(/₹([\d.,]+) per kilo with transport/)?.[1]
    for (const m of CROPS.onion.markets.filter((x) => x.kind === 'wholesale' && x.gapPct > 25 && x.daysOld <= 3).slice(0, 4)) {
      await go(page, `#/market/${m.id}`, '.card .big')
      if (!(await page.locator('.trip input').count())) continue
      await page.locator('.trip input').first().fill('1000')
      const small = await landed()
      await page.locator('.trip input').first().fill('20000')
      const big = await landed()
      if (small && big) return void (assert.ok(Number(big) <= Number(small), `${m.id}: ${small} then ${big}`), await context.close())
    }
    assert.fail('no market showed a cheaper one nearby')
  })
})

describe('languages', { concurrency: 2 }, () => {
  const english = words('en')
  for (const lang of LANGS)
    test(lang, async () => {
      const { context, page, errors } = await open('phone', { lang })
      const mine = words(lang)
      assert.deepEqual(Object.keys(mine).sort(), Object.keys(english).sort())
      const kl = CROPS.tomato.markets.find((m) => m.state === 'KL' && m.quiet != null)
      for (const [hash, wait] of [['#/', '.card .big'], [`#/market/${kl.id}`, '.why td'], ['#/map/tomato', '.tiles button'], ['#/how', '#covered td']]) {
        await go(page, hash, wait)
        await page.evaluate(() => document.querySelectorAll('details').forEach((d) => (d.open = true)))
        // The agencies whose prices we compared keep their official English names.
        const text = data('validation.json').crossCheck.sources.reduce((all, name) => all.replaceAll(name, ''), await page.innerText('body'))
        assert.doesNotMatch(text, /\{\w+\}|\bundefined\b|\bNaN\b/, `${lang} ${hash}`)
        const raw = Object.keys(english).filter((k) => k.includes('.') && text.split(/\s+/).includes(k))
        assert.deepEqual(raw, [], `${lang} ${hash}: text keys on the page`)
        if (lang !== 'en') {
          const left = Object.entries(english).filter(([k, v]) => v.length > 8 && !v.includes('{') && v !== mine[k] && text.includes(v))
          assert.deepEqual(left, [], `${lang} ${hash}: still in English`)
        }
        assert.ok((await sideways(page)) <= 0, `${lang} ${hash}: sticks out sideways`)
      }
      assert.deepEqual(errors, [])
      await context.close()
    })
})

describe('without a mouse', () => {
  test('find a market, read the chart, use the map', async () => {
    const { context, page } = await open('desktop')
    await go(page, '#/', '.card .big')
    for (let i = 0; i < 30 && (await page.evaluate(() => document.activeElement?.getAttribute('role'))) !== 'combobox'; i++) await page.keyboard.press('Tab')
    assert.equal(await page.evaluate(() => document.activeElement?.getAttribute('role')), 'combobox', 'Tab reaches the search box')
    await page.keyboard.type('Lasalgaon')
    await page.waitForSelector('[role=option]')
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('ArrowUp')
    await page.keyboard.press('Enter')
    await page.waitForFunction(() => location.hash.includes('lasalgaon'))
    assert.match(await shownMarket(page), /lasalgaon/)
    // The chart of the market just chosen, not the one it replaces.
    await page.locator('.history[aria-label*=Lasalgaon]:has(.line)').focus()
    await page.keyboard.press('ArrowLeft')
    assert.match(await page.innerText('.tip'), /₹/)
    await go(page, '#/map', '.map svg .dot')
    await page.locator('.map > svg').focus()
    const first = await page.innerText('.picked-card b')
    await page.keyboard.press('ArrowRight')
    assert.notEqual(await page.innerText('.picked-card b'), first)
    const all = await page.locator('.list tbody tr').count()
    await page.locator('.tiles button').first().focus()
    await page.keyboard.press('Enter')
    assert.equal(await page.locator('.tiles button').first().getAttribute('aria-pressed'), 'true')
    assert.ok((await page.locator('.list tbody tr').count()) <= all)
    // Everything that can be focused shows where the focus is.
    assert.notEqual(await page.evaluate(() => getComputedStyle(document.activeElement).outlineStyle), 'none')
    await context.close()
  })
})

describe('without a connection', () => {
  test('opens after a single visit, with the server gone', async () => {
    const away = await serve()
    const url = `http://127.0.0.1:${away.address().port}/`
    const { context, page } = await open('phone', { lang: 'ta', workers: 'allow' })
    await page.goto(`${url}#/`)
    await page.waitForSelector('.card .big')
    // Wait until everything on the page is saved (src/main.tsx). Asked in a loop: waitForFunction does not wait for a promise.
    const missing = () =>
      page.evaluate(async () => {
        const kept = (await (await caches.open('mandiscreen-v2')).keys()).map((r) => r.url)
        const code = [...document.querySelectorAll('script[src], link[rel=stylesheet]')].map((e) => e.src || e.href)
        return [...code, '/assets/ta-', '/data/series/'].filter((need) => !kept.some((u) => u.includes(need)))
      })
    const until = Date.now() + 5000
    while ((await missing()).length && Date.now() < until) await page.waitForTimeout(50)
    assert.deepEqual(await missing(), [], 'saved within five seconds of the first price, also on a slow machine')
    await stop(away)
    await page.reload()
    await page.waitForSelector('.card .big', { timeout: 10000 })
    assert.match(await page.innerText('main'), /வெங்காய/, 'in the chosen language')
    await page.waitForSelector('.history .line.this').catch(async () => {
      const seen = await page.evaluate(async () => {
        const cache = await caches.open('mandiscreen-v2')
        return { market: document.querySelector('.market h2')?.textContent, chart: document.querySelector('.history')?.outerHTML.slice(0, 300), kept: (await cache.keys()).map((r) => r.url).filter((u) => u.includes('/series/')) }
      })
      assert.fail(`no price chart offline: ${JSON.stringify(seen)}`)
    })
    await page.evaluate(() => (location.hash = '#/how'))
    await page.waitForSelector('#covered td')
    await context.close()
  })
})
