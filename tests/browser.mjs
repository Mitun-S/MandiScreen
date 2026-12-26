// Shared by the browser tests and the README screenshots: the built site on a local address, and an installed browser.
import { spawn, spawnSync } from 'node:child_process'
import { existsSync, mkdtempSync, rmSync } from 'node:fs'
import { readFile } from 'node:fs/promises'
import { createServer } from 'node:http'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { extname, join, resolve } from 'node:path'
import { gzipSync } from 'node:zlib'

const { chromium } = createRequire(resolve(import.meta.dirname, '../web/package.json'))('playwright-core')
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.woff2': 'font/woff2', '.png': 'image/png', '.webmanifest': 'application/manifest+json' }

/** The site as plain files, plus the health answer a server gives when both of its extras are off. */
export const serve = (dist) =>
  new Promise((done) => {
    const server = createServer(async (req, res) => {
      const path = new URL(req.url, 'http://x').pathname
      if (path === '/api/health') return res.writeHead(200, { 'content-type': 'application/json' }).end('{"livePrices":false,"votes":false}')
      if (path === '/data/today.json') return res.writeHead(200, { 'content-type': 'application/json' }).end('{"markets":{}}')
      if (path === '/data/today.jsonz') return res.writeHead(200).end(gzipSync('{"markets":{}}'))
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
export const stop = (server) =>
  new Promise((done) => {
    server.close(done)
    server.closeAllConnections()
  })
/** The Chrome or Edge that is already on this computer. */
export const start = async () => {
  for (const channel of ['chrome', 'msedge']) {
    try {
      return await chromium.launch({ channel })
    } catch (e) {
      if (channel === 'msedge') throw e
    }
  }
}

/** The same site from its real server (server/site.py), with votes kept in a folder that is thrown away afterwards. */
export const startServer = async (dist) => {
  const root = resolve(import.meta.dirname, '..')
  const own = ['.venv/Scripts/python.exe', '.venv/bin/python'].map((p) => join(root, p)).find(existsSync)
  const free = await new Promise((done) => {
    const probe = createServer().listen(0, '127.0.0.1', () => {
      const { port } = probe.address()
      probe.close(() => done(port))
    })
  })
  const folder = mkdtempSync(join(tmpdir(), 'mandiscreen-'))
  let said = ''
  const child = spawn(own ?? 'python', ['-m', 'granian', '--interface', 'asgi', '--host', '127.0.0.1', '--port', String(free), '--workers', '1', 'server.site:app'], {
    cwd: root,
    env: { ...process.env, SITE_DIST: dist, FEEDBACK_DB: join(folder, 'votes.sqlite'), DATA_GOV_KEY: '', PUSH_CONTACT: 'https://example.org/contact', PAGES_URL: '', PYTHONUTF8: '1' },
  })
  for (const out of [child.stdout, child.stderr]) out.on('data', (d) => (said += d))
  const home = `http://127.0.0.1:${free}/`
  for (let i = 0; ; i++) {
    const ready = await fetch(`${home}api/v1/health`).then((r) => r.ok, () => false)
    if (ready) break
    if (i > 150 || child.exitCode != null) throw new Error(`the server did not start:\n${said}`)
    await new Promise((done) => setTimeout(done, 200))
  }
  const close = async () => {
    const ended = new Promise((done) => child.once('exit', done))
    // On Windows a kill reaches only the first process and leaves the server's worker running.
    if (process.platform === 'win32') spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'])
    else child.kill()
    await ended
    rmSync(folder, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 })
  }
  return { home, close }
}
