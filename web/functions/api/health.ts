// GET /api/health -> what this Cloudflare Pages site has switched on, in the same shape as server/site.py /api/health.
// The app (web/src/data.ts serverFeatures) reads it: today's price needs the DATA_GOV_KEY secret, votes need the
// FEEDBACK KV namespace. Each is switched on by itself.
type Context = { env: { DATA_GOV_KEY?: string; FEEDBACK?: unknown } }

export function onRequestGet({ env }: Context) {
  return Response.json(
    { ok: true, livePrices: Boolean(env.DATA_GOV_KEY?.trim()), votes: Boolean(env.FEEDBACK), host: 'cloudflare-pages' },
    { headers: { 'Cache-Control': 'no-store' } },
  )
}
