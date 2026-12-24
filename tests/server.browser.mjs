// The app on its real server (server/site.py), in a real browser: every crop opens under the server's security headers,
// the report comes as a PDF in the reader's language, and a vote is counted once.
//   node --test tests/server.browser.mjs         needs web/dist (or DIST=some/folder) and the Python requirements
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { after, before, test } from 'node:test'
import { start, startServer } from './browser.mjs'

const root = resolve(import.meta.dirname, '..')
const dist = resolve(process.env.DIST ?? join(root, 'web/dist'))
const words = (lang) => JSON.parse(readFileSync(join(root, `web/src/i18n/${lang}.json`), 'utf8'))
let site, browser
before(async () => {
  ;[site, browser] = await Promise.all([startServer(dist), start()])
})
after(async () => {
  await browser?.close()
  await site?.close()
})
async function open(lang) {
  const context = await browser.newContext({ viewport: { width: 375, height: 812 }, locale: 'en-IN', acceptDownloads: true })
  await context.addInitScript((l) => localStorage.setItem('lang', l), lang)
  const page = await context.newPage()
  page.setDefaultTimeout(10000)
  const errors = []
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  page.on('pageerror', (e) => errors.push(String(e)))
  return { context, page, errors }
}

test('every page works under the server, with nothing blocked by its security headers', async () => {
  const { context, page, errors } = await open('en')
  for (const hash of ['#/', '#/tomato', '#/potato', '#/carrot', '#/map', '#/how']) {
    await page.goto(`${site.home}${hash}`)
    await page.waitForSelector('main h1, main h2')
    await page.waitForLoadState('networkidle')
  }
  assert.deepEqual(errors, [])
  await context.close()
})

for (const lang of ['ta', 'hi'])
  test(`the report downloads as a PDF: ${lang}`, async () => {
    const { context, page } = await open(lang)
    await page.goto(`${site.home}#/market/mh-lasalgaon`)
    const coming = page.waitForEvent('download')
    await page.getByRole('link', { name: words(lang)['act.print'] }).click()
    const file = await coming
    assert.equal(file.suggestedFilename(), `mandiscreen-mh-lasalgaon-${lang}.pdf`)
    assert.equal(readFileSync(await file.path()).subarray(0, 4).toString(), '%PDF')
    await context.close()
  })

test('a vote is counted, and remembered on this phone', async () => {
  const { context, page, errors } = await open('en')
  const totals = () => fetch(`${site.home}api/v1/feedback`).then((r) => r.json())
  const { yes } = await totals()
  await page.goto(`${site.home}#/market/tomato-ka-kadur`)
  await page.getByRole('button', { name: words('en')['fb.yes'], exact: true }).click()
  await page.getByText(words('en')['fb.thanks']).waitFor()
  await page.waitForFunction(() => localStorage.getItem('voted:tomato-ka-kadur') === '1')
  assert.equal((await totals()).yes, yes + 1)
  assert.deepEqual(errors, [])
  await context.close()
})
