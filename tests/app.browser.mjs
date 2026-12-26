// The built app in a real browser (installed Chrome or Edge): every crop and state on a phone and a desktop, all seven
// languages, keyboard only, and with the server switched off.
//   node --test tests/app.browser.mjs            tests web/dist (run "npm run build" in web/ first)
//   DIST=some/folder node --test tests/app.browser.mjs
// The public site has gzipped copies of its data: python deploy/hf_static.py --pack-only web/dist, then the same test again.
import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { after, before, describe, test } from 'node:test'
import { serve as serveFolder, start, stop } from './browser.mjs'

const root = resolve(import.meta.dirname, '..')
const dist = resolve(process.env.DIST ?? join(root, 'web/dist'))
const serve = () => serveFolder(dist)
const words = (lang) => JSON.parse(readFileSync(join(root, `web/src/i18n/${lang}.json`), 'utf8'))
const data = (path) => JSON.parse(readFileSync(join(dist, 'data', path), 'utf8'))
const LANGS = ['en', 'ta', 'hi', 'mr', 'te', 'kn', 'ml']
const STATES = ['TN', 'KL', 'KA', 'AP', 'TS', 'MH']
const CROPS = { onion: data('index.json'), tomato: data('crops/tomato.json'), potato: data('crops/potato.json'), carrot: data('crops/carrot.json') }
const SIZES = { phone: { width: 375, height: 812 }, desktop: { width: 1366, height: 850 } }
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
          for (const s of [m.near != null && 'Nearby price', 'What will I take home?', 'Price history', m.flag !== 'weak' && 'Why this answer']) if (s) assert.ok(text.includes(s), `${at}: "${s}" is missing`)
          assert.ok((await sideways(page)) <= 0, `${at}: sticks out sideways`)
        }
      }
      assert.deepEqual(errors, [])
      await context.close()
    })
})

describe('opening page', () => {
  test('a page file that is gone (a new version was published) means one reload, then a message, never an empty page', async () => {
    const { context, page } = await open('phone')
    await context.route('**/assets/MapPage-*', (r) => r.fulfill({ status: 404 }))
    let loads = 0
    page.on('request', (r) => r.isNavigationRequest() && loads++)
    await go(page, '#/map', '.wait:not(:empty)')
    await page.waitForTimeout(500) // would show a reload that never ends
    assert.equal(loads, 2)
    assert.ok(await page.isVisible('header'))
    await context.close()
  })

  test('asks for each price file once: the gzipped copy where the host has one, else the plain file', async () => {
    const packed = existsSync(join(dist, 'data/index.jsonz'))
    const { context, page, errors } = await open('phone')
    const asked = []
    page.on('request', (r) => asked.push(new URL(r.url()).pathname))
    await go(page, '#/tomato', '.card .big')
    await page.waitForLoadState('networkidle')
    for (const name of ['index', 'crops/tomato']) assert.deepEqual(asked.filter((p) => p.startsWith(`/data/${name}.json`)), [`/data/${name}.json${packed ? 'z' : ''}`])
    assert.deepEqual(errors, [])
    await context.close()
  })

  test('starts from the plain code file when the gzipped one is damaged or missing', async () => {
    for (const reply of [{ body: 'not gzip' }, { status: 404 }]) {
      const { context, page } = await open('phone')
      await context.route('**/*.jsz', (r) => r.fulfill(reply))
      await go(page, '#/', '.card .big')
      await context.close()
    }
  })

  test('falls back to the plain file when a gzipped copy is damaged or missing', async () => {
    const { context, page } = await open('phone')
    await page.addInitScript(() => document.documentElement.append(Object.assign(document.createElement('meta'), { name: 'packed' })))
    await context.route('**/data/index.jsonz', (r) => r.fulfill({ body: 'not gzip' }))
    await context.route('**/data/crops/tomato.jsonz', (r) => r.fulfill({ status: 404 }))
    await go(page, '#/tomato', '.card .big')
    await go(page, '#/', '.card .big')
    await context.close()
  })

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

  test('a seller sees the money left in hand, also when it is nothing', async () => {
    const { context, page, errors } = await open('phone')
    const start = CROPS.onion.markets.find((m) => m.kind === 'wholesale' && m.daysOld <= 2 && m.gapPct < -10 && m.lat != null)
    await go(page, `#/market/${start.id}`, '.take .stops li')
    const money = (text) => Number(text.replace(/[^\d]/g, ''))
    const [bags, perKm] = [page.locator('.take .trip:not(.extras) input').nth(0), page.locator('.take .trip:not(.extras) input').nth(1)]
    // The market on screen needs no trip: price x load, with nothing taken off yet.
    const own = page.locator('.stops .own')
    const price = Number((await own.locator('p span').first().innerText()).match(/₹([\d.,]+)/)[1])
    await bags.fill('4')
    assert.ok(Math.abs(money(await own.locator('b').innerText()) - price * 400) <= 21, 'price x 400 kg') // the price per kilo on screen is rounded
    const before = money(await own.locator('b').innerText())
    await page.locator('.take summary').click()
    const extras = page.locator('.extras input')
    await extras.nth(0).fill('20')
    await extras.nth(1).fill('5')
    await extras.nth(2).pressSequentially('0.5')
    await extras.nth(3).fill('70')
    assert.ok(Math.abs(money(await own.locator('b').innerText()) - (before - 25 * 4 - before * 0.005 - 70)) <= 1, 'every cost is taken off once')
    // The list is sorted by money in hand, best first, and the box above names the first one.
    await page.locator('.take .all').click()
    const hands = await page.locator('.stops li:not(:has(small.odd)) b').evaluateAll((all) => all.map((b) => (b.classList.contains('loss') ? -1 : 1) * Number(b.textContent.replace(/[^\d]/g, ''))))
    assert.deepEqual(hands, [...hands].sort((a, b) => b - a))
    assert.ok((await page.innerText('.take-best')).includes(await page.locator('.stops li a').first().innerText()))
    // Unusual prices are listed too, after all the others and with a warning.
    const odd = await page.locator('.stops li').evaluateAll((all) => all.map((li) => Boolean(li.querySelector('small.odd'))))
    assert.deepEqual(odd, [...odd].sort((a, b) => a - b))
    // Emptying the only cost left must not fold the box away under the seller's thumb.
    for (const i of [0, 1, 2, 3]) await extras.nth(i).fill('')
    assert.ok(await extras.nth(0).isVisible())
    // Costs above the price: said before the truck is loaded, and no market is called best.
    await extras.nth(0).fill('1000')
    await extras.nth(3).fill('100000')
    await page.waitForSelector('.take-best.loss')
    assert.match(await page.innerText('.take-best'), /Every trip loses money/)
    assert.match(await own.locator('b').innerText(), /You lose/)
    // Kept on this phone for the next visit.
    await bags.fill('6')
    await perKm.fill('30')
    await page.reload()
    await page.waitForSelector('.take .stops li')
    assert.ok(await extras.nth(0).isVisible(), 'costs that count are in sight')
    assert.deepEqual([await bags.inputValue(), await perKm.inputValue(), await extras.nth(0).inputValue()], ['6', '30', '1000'])
    await bags.fill('')
    assert.match(await page.innerText('.take'), /Type how many bags you have/)
    assert.ok((await sideways(page)) <= 0)
    assert.deepEqual(errors, [])
    await context.close()
  })

  test('the money is counted from where the seller is, and the place is not kept or sent', async () => {
    const { context, page, errors } = await open('phone')
    const start = CROPS.onion.markets.find((m) => m.kind === 'wholesale' && m.state === 'MH' && m.daysOld <= 2 && m.lat != null)
    await context.grantPermissions(['geolocation'])
    await context.setGeolocation({ latitude: 19.6123, longitude: 74.3123 })
    const sent = []
    page.on('request', (r) => sent.push(`${r.url()} ${r.postData() ?? ''}`))
    await go(page, `#/market/${start.id}`, '.take .stops li')
    assert.doesNotMatch(await page.innerText('.stops .own'), /km/)
    await page.locator('.take .trip:not(.extras) input').first().fill('2')
    await page.locator('.take-from button').click()
    await page.waitForFunction(() => /Counted from where you are now/.test(document.querySelector('.take').innerText))
    assert.match(await page.innerText('.stops .own'), /about \d+ km/)
    // With 2 bags a shared truck pays. The message has the sum, and not the place.
    const link = new URL(await page.locator('.together a').getAttribute('href'))
    const message = link.searchParams.get('text')
    assert.equal(link.host, 'wa.me')
    assert.match(message, /I have 2 bags .* onion for .*, about \d+ km away.* If we fill one truck with \d+ bags/)
    const kept = await page.evaluate(() => JSON.stringify(localStorage))
    for (const text of [message, kept, ...sent]) assert.doesNotMatch(text, /19\.6123|74\.3123/)
    await page.locator('.take-from button').click()
    assert.match(await page.innerText('.take'), /Counted from/)
    assert.doesNotMatch(await page.innerText('.stops .own'), /km/)
    assert.deepEqual(errors, [])
    await context.close()
  })

  test('a buyer gets other answers than a seller', async () => {
    const { context, page } = await open('phone', { role: 'buy' })
    const keep = { onion: /Onions keep for weeks/, tomato: /Tomatoes keep only a few days/, potato: /Potatoes keep for weeks/, carrot: /Carrots keep only a few days/ }
    for (const crop of Object.keys(CROPS)) {
      await go(page, `#/${crop}`, '.card .big')
      const text = await page.innerText('main')
      for (const s of [/Is the price high\?/, /Stock up or wait\?/, /Where is it cheapest\?/, keep[crop]]) assert.match(text, s, crop)
      assert.doesNotMatch(text, /Sell today or wait|What will I take home|Check my bill/)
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

describe('check my bill', { concurrency: 2 }, () => {
  const law = JSON.parse(readFileSync(join(root, 'web/src/charges.json'), 'utf8'))
  const NAMES = ['commission', 'fee', 'loading', 'weighing', 'cut', 'donation', 'other', 'own']
  const fill = async (page, w, values) => {
    if (await page.locator('#bill > button').count()) await page.locator('#bill > button').click()
    await page.waitForSelector('#bill input')
    await page.evaluate(() => (document.querySelector('#bill details').open = true))
    for (const [key, value] of Object.entries(values)) await page.locator('#bill').getByLabel(w[key], { exact: true }).fill(String(value))
  }
  const link = async (page) => new URL(await page.locator('#bill a[href*="wa.me"]').getAttribute('href')).searchParams.get('text')

  test('the sum, the cuts that are not the seller\'s, and the letter; nothing is sent or kept', async () => {
    const { context, page, errors } = await open('phone')
    const m = CROPS.onion.markets.find((x) => x.state === 'MH' && x.kind === 'wholesale')
    await go(page, `#/market/${m.id}`, '#bill > button')
    await page.waitForLoadState('networkidle')
    const w = words('en')
    await fill(page, w, {})
    assert.match(await page.innerText('#bill'), /Type the weight and the price first/)
    const sent = []
    page.on('request', (r) => sent.push(r.url()))
    await fill(page, w, { 'bill.in.weight': 1200, 'bill.in.price': 1600, 'bill.commission': 1152, 'bill.loading': 300, 'bill.in.brought': 1210, 'bill.in.paid': 17000 })
    const box = await page.innerText('#bill')
    for (const says of ['1,200 kg at ₹16 per kilo comes to ₹19,200.', 'After these cuts you should get ₹17,748.', '₹1,312 was taken that is not yours to pay.', 'You were paid ₹748 less than the bill\'s own sum.', 'Weight cut: 10 kg', '6.0% of the sale.']) assert.ok(box.includes(says), says)
    assert.deepEqual(await page.locator('.bill-lines a').allInnerTexts(), ['Section 31(2)', 'Section 39'])
    const letter = await link(page)
    for (const says of [`To the Secretary, market committee, `, '₹1,312 paid back to me', '- Commission: ₹1,152 (Maharashtra Agricultural Produce Marketing (Development and Regulation) Act, 1963, Section 31(2))', 'Cuts on the bill: ₹1,452. That leaves ₹17,748 for me.', 'I was paid ₹748 less', '- Loading and unloading: ₹300']) assert.ok(letter.includes(says), `${says} in ${letter}`)
    // Only the letter prints, and the price slip is back afterwards.
    await page.evaluate(() => (window.print = () => (window.printed = document.querySelectorAll('.bill-slip').length)))
    await page.emulateMedia({ media: 'print' })
    assert.equal(await page.locator('.slip:visible').count(), 1)
    await page.evaluate(() => [...document.querySelectorAll('#bill button')].at(-1).click())
    assert.equal(await page.evaluate(() => window.printed), 1)
    assert.deepEqual(await page.locator('.slip:visible h1').allInnerTexts(), [letter.split('\n')[0]])
    await page.evaluate(() => dispatchEvent(new Event('afterprint')))
    await page.waitForFunction(() => !document.querySelector('.bill-slip'))
    assert.equal(await page.locator('.slip:visible').count(), 1)
    await page.emulateMedia({ media: 'screen' })
    // A right bill is called right, and one that leaves nothing says so.
    await fill(page, w, { 'bill.commission': '', 'bill.loading': '', 'bill.in.brought': '', 'bill.own': 200, 'bill.in.paid': 19000 })
    assert.match(await page.innerText('#bill'), /The sum is right\./)
    assert.equal(await page.locator('#bill a[href*="wa.me"]').count(), 0, 'nothing to complain about')
    await fill(page, w, { 'bill.own': 19200, 'bill.in.paid': '' })
    assert.match(await page.innerText('#bill'), /nothing is left for you/)
    await fill(page, w, { 'bill.own': 19300 })
    assert.match(await page.innerText('#bill'), /you would have to pay ₹100 yourself/)
    assert.deepEqual(sent, [])
    assert.doesNotMatch(await page.evaluate(() => JSON.stringify({ ...localStorage })), /1152|19300/)
    assert.deepEqual(errors, [])
    await context.close()
  })

  test('every crop, state and kind of market follows the rules file', async () => {
    const { context, page, errors } = await open('phone')
    const w = words('en')
    const seen = new Set()
    for (const [crop, index] of Object.entries(CROPS))
      for (const state of STATES)
        for (const kind of ['wholesale', 'farmers']) {
          const m = index.markets.find((x) => x.state === state && x.kind === kind)
          if (!m) continue
          seen.add(state)
          await go(page, `#/market/${m.id}`, '#bill > button')
          await page.waitForFunction((id) => location.hash.endsWith(id), m.id)
          await fill(page, w, { 'bill.in.weight': 1000, 'bill.in.price': 2000, ...Object.fromEntries(NAMES.map((n) => [`bill.${n}`, 10])) })
          const rules = law.states[state][kind] ?? {}
          const rows = await page.locator('.bill-lines li').allInnerTexts()
          assert.equal(rows.length, NAMES.length)
          for (const [i, n] of NAMES.entries()) assert.ok(rows[i].includes(w[`bill.is.${n === 'own' ? 'own' : (rules[n]?.[0] ?? 'unknown')}`]), `${crop} ${state} ${kind} ${n}: ${rows[i]}`)
          const back = 10 * Object.values(rules).filter(([s]) => ['buyer', 'free', 'no'].includes(s)).length
          const text = await page.innerText('#bill')
          assert.equal(text.includes('that is not yours to pay'), back > 0, `${crop} ${state} ${kind}`)
          if (back) assert.ok(text.includes(`₹${back} was taken`), `${crop} ${state} ${kind}`)
          assert.equal(/We found no market law/.test(text), state === 'KL')
          assert.equal(/G\.O\. 58/.test(text), state === 'AP')
          assert.ok((await sideways(page)) <= 0, `${crop} ${state} ${kind}`)
        }
    assert.deepEqual([...seen].sort(), [...STATES].sort())
    assert.deepEqual(errors, [])
    await context.close()
  })

  test('in every language', async () => {
    const english = words('en')
    const markets = ['MH', 'KA', 'TN', 'AP', 'TS', 'KL', 'MH'].map((s) => Object.values(CROPS).flatMap((c) => c.markets).find((x) => x.state === s))
    for (const [i, lang] of LANGS.entries()) {
      const { context, page, errors } = await open('phone', { lang })
      const w = words(lang)
      for (const m of new Set([markets[i], markets[0]])) {
        await go(page, `#/market/${m.id}`, '#bill > button')
        await fill(page, w, { 'bill.in.weight': 1000, 'bill.in.price': 2000, 'bill.in.brought': 1010, 'bill.in.paid': 15000, ...Object.fromEntries(NAMES.map((n) => [`bill.${n}`, 10])) })
        const text = `${await page.innerText('#bill')} ${await link(page)}`
        assert.doesNotMatch(text, /\{\w+\}|undefined|NaN/, lang)
        if (lang !== 'en') assert.deepEqual(Object.entries(english).filter(([k, v]) => k.startsWith('bill.') && v.length > 8 && !v.includes('{') && text.includes(v)), [], `${lang}: still in English`)
        assert.ok((await sideways(page)) <= 0, `${lang} ${m.id}`)
      }
      assert.deepEqual(errors, [])
      await context.close()
    }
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
      // Each script's own letters arrive, and only those: the largest file is 257 KB.
      const script = { ta: 'Tamil', hi: 'Devanagari', mr: 'Devanagari', te: 'Telugu', kn: 'Kannada', ml: 'Malayalam' }[lang]
      const fonts = await page.evaluate(() => document.fonts.ready.then((all) => [...new Set([...all].filter((f) => f.status === 'loaded').map((f) => f.family.split(' ')[1]))].sort()))
      assert.deepEqual(fonts, ['Latin', script].filter(Boolean).sort())
      assert.deepEqual(errors, [])
      await context.close()
    })
})

describe('a market whose price history has ended', () => {
  const shown = async (today) => {
    const { context, page } = await open('phone')
    await context.route('**/data/today.json*', (r) => r.fulfill(r.request().url().endsWith('z') ? { status: 404 } : { json: { markets: today } }))
    await go(page, '#/market/tn-mecheri', '.gone')
    await page.waitForTimeout(300)
    const text = await page.innerText('.gone')
    await context.close()
    return text
  }
  test('says it stopped when no list has a price', async () => assert.match(await shown({}), /stopped reporting/))
  test('shows the price of today, and no verdict, when the daily list has one', async () => {
    const text = await shown({ 'tn-mecheri': { price: 4000, date: '2099-01-02' } })
    assert.match(text, /₹40 per kilo.*2 Jan 2099/)
    assert.doesNotMatch(text, /stopped reporting/)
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
  test('opens after a single visit, with the server gone', async (t) => {
    const away = await serve()
    t.after(() => away.listening && stop(away)) // a failed check must not leave it running
    const url = `http://127.0.0.1:${away.address().port}/`
    const { context, page } = await open('phone', { lang: 'ta', workers: 'allow' })
    await page.goto(`${url}#/`)
    await page.waitForSelector('.card .big')
    // Wait until everything on the page is saved (src/main.tsx). Asked in a loop: waitForFunction does not wait for a promise.
    const missing = () =>
      page.evaluate(async () => {
        const kept = (await (await caches.open('mandiscreen-v2')).keys()).map((r) => r.url)
        const code = [...document.querySelectorAll('script[src], link[rel=stylesheet]')].map((e) => e.src || e.href)
        return [...code, '/assets/ta-', '/assets/MapPage-', '/assets/How-', '/assets/Bill-', '/data/series/'].filter((need) => !kept.some((u) => u.includes(need)))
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
    await page.locator('#bill > button').click()
    await page.waitForSelector('#bill input')
    await page.evaluate(() => (location.hash = '#/how'))
    await page.waitForSelector('#covered td')
    await page.evaluate(() => (location.hash = '#/map'))
    await page.waitForSelector('.map svg .dot')
    await context.close()
  })
})

describe('your markets', () => {
  test('a followed market says what changed since the last look, then counts as read', async () => {
    const { context, page, errors } = await open('phone')
    const m = CROPS.tomato.markets.find((x) => x.flag === 'normal')
    const flagged = CROPS.carrot.markets.find((x) => x.flag === 'look')
    await go(page, `#/market/${m.id}`, '.market h2')
    assert.equal(await page.locator('.yours').count(), 0, 'nothing is followed yet')
    await page.getByRole('button', { name: 'Follow this market' }).click()
    await page.getByRole('button', { name: 'Following', pressed: true }).waitFor()
    assert.match(await page.innerText('.yours'), /No change since you last looked/)
    // As if it had last been opened some days ago.
    await page.evaluate(([a, b]) => localStorage.setItem('follow', JSON.stringify({ [a]: { price: 1000, date: '2026-01-01', flag: 'normal' }, [b]: { price: 1000, date: '2026-01-01', flag: 'normal' }, 'mh-closed-long-ago': { price: 1, date: '2020-01-01', flag: 'normal' } })), [m.id, flagged.id])
    await go(page, '#/potato', '.yours li')
    await page.reload()
    await page.waitForSelector('.yours li')
    const rows = await page.locator('.yours li').allInnerTexts()
    assert.equal(rows.length, 2, rows.join(' / '))
    assert.match(rows[0], /Now looks unusual/)
    assert.match(rows[1], /It was ₹10 when you last looked/)
    assert.ok((await sideways(page)) <= 0)
    await page.locator('.yours li a').first().click()
    await page.waitForFunction((id) => JSON.parse(localStorage.getItem('follow'))[id].flag === 'look', flagged.id)
    assert.equal(await page.getByRole('button', { name: 'Notify me' }).count(), 0, 'plain files cannot send notifications')
    await page.getByRole('button', { name: 'Following' }).click()
    assert.equal(await page.evaluate((id) => id in JSON.parse(localStorage.getItem('follow')), flagged.id), false)
    assert.deepEqual(errors, [])
    await context.close()
  })

  test('a flagged market shows its case file in every language', async () => {
    const { cases } = data('cases.json')
    assert.ok(cases.length, 'no case to test with')
    for (const lang of LANGS) {
      const { context, page, errors } = await open('phone', { lang })
      const c = cases[LANGS.indexOf(lang) % cases.length]
      await go(page, `#/market/${c.market}`, '.case')
      const box = await page.innerText('.case')
      const w = words(lang)
      for (const s of [w['case.title'], w['case.intro'], w[`case.next.${c.next}`]]) assert.ok(box.includes(s), `${lang} ${c.market}: ${s}`)
      assert.equal(await page.locator('.case li').count(), c.checks.filter((x) => x.found !== 'unknown').length)
      assert.doesNotMatch(box, /\{\w+\}|undefined|NaN/)
      assert.ok((await sideways(page)) <= 0, lang)
      assert.deepEqual(errors, [])
      await context.close()
    }
  })
})
