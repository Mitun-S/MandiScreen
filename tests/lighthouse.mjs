// Google Lighthouse on the built app, served the way the free host serves it: plain files, nothing compressed on the way.
//   node tests/lighthouse.mjs [folder] [--runs 3]     (default web/dist; run "npm run build" in web/ first)
// The middle of three runs counts, because one run can be slowed down by whatever else the computer is doing.
import { spawn } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { serve, stop } from './browser.mjs'

const VERSION = '13.9.0'
const args = process.argv.slice(2)
const runs = args.includes('--runs') ? Number(args.splice(args.indexOf('--runs'), 2)[1]) : 3
const dist = resolve(args[0] ?? join(import.meta.dirname, '../web/dist'))
// Performance is an estimate that moves by a few points from run to run; the other scores do not.
const LEAST = { performance: 90, accessibility: 100, 'best-practices': 100, seo: 100 }
const PAGES = [['start page, phone', '', []], ['map, phone', '#/map/tomato', []], ['results, phone', '#/how', []], ['start page, desktop', '', ['--preset=desktop']]]

const middle = (list) => list.toSorted((a, b) => a - b)[list.length >> 1]
const out = mkdtempSync(join(tmpdir(), 'lighthouse-'))
const server = await serve(dist)
const home = `http://127.0.0.1:${server.address().port}/`
let failed = false
try {
  for (const [name, hash, extra] of PAGES) {
    const got = []
    for (let i = 0; i < runs; i++) {
      const file = join(out, `${got.length}.json`)
      rmSync(file, { force: true })
      const cmd = ['--yes', `lighthouse@${VERSION}`, `"${home}${hash}"`, '--quiet', '--output=json', `--output-path="${file}"`, '--only-categories=performance,accessibility,best-practices,seo', '--chrome-flags="--headless=new --no-sandbox"', ...extra]
      let said = ''
      await new Promise((done) => {
        const child = spawn('npx', cmd, { shell: true })
        for (const s of [child.stdout, child.stderr]) s.on('data', (d) => (said += d))
        child.on('exit', done)
      })
      // On Windows, Lighthouse can fail to delete Chrome's folder after a good run, so the report counts, not the exit code.
      try {
        got.push(JSON.parse(readFileSync(file, 'utf8')))
      } catch {
        throw new Error(`no report for ${name}:\n${said}`)
      }
    }
    const scores = Object.fromEntries(Object.keys(LEAST).map((k) => [k, middle(got.map((r) => Math.round((r.categories[k].score ?? 0) * 100)))]))
    const time = (id) => `${(middle(got.map((r) => r.audits[id].numericValue)) / 1000).toFixed(1)} s`
    console.log(`${name}: ${Object.entries(scores).map(([k, v]) => `${k} ${v}`).join(', ')}; main content ${time('largest-contentful-paint')}, first content ${time('first-contentful-paint')}, all runs ${got.map((r) => Math.round(r.categories.performance.score * 100)).join(' ')}`)
    for (const [k, least] of Object.entries(LEAST))
      if (scores[k] < least) {
        failed = true
        console.log(`  too low: ${k} ${scores[k]}, at least ${least}`)
        for (const ref of got[0].categories[k].auditRefs) {
          const a = got[0].audits[ref.id]
          if (a.score !== null && a.score < 0.9 && ref.weight > 0) console.log(`    ${a.title}${a.displayValue ? `: ${a.displayValue}` : ''}`)
        }
      }
  }
} finally {
  await stop(server)
  rmSync(out, { recursive: true, force: true })
}
process.exit(failed ? 1 : 0)
