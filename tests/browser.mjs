// Shared by the browser tests and the README screenshots: the built site on a local address, and an installed browser.
import { readFile } from 'node:fs/promises'
import { createServer } from 'node:http'
import { createRequire } from 'node:module'
import { extname, join, resolve } from 'node:path'

const { chromium } = createRequire(resolve(import.meta.dirname, '../web/package.json'))('playwright-core')
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.woff2': 'font/woff2', '.png': 'image/png', '.webmanifest': 'application/manifest+json' }

/** The site as plain files, plus the health answer a server gives when both of its extras are off. */
export const serve = (dist) =>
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
