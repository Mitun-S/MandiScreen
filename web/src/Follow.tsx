import { useEffect, useState, useSyncExternalStore } from 'react'
import { Icon } from './Icon'
import { cropOf, kilo, loadIndex, loadStopped, serverFeatures, type Crop, type Market, type Stopped } from './data'
import { follow, followed, MOST, newsOf, onChange, unfollow } from './followed'
import { useWords, type Key } from './i18n'
import { useNames } from './sentences'

const useFollowed = () => useSyncExternalStore(onChange, followed)

const tellServer = (endpoint: string, markets: string[]) =>
  fetch('/api/v1/alerts/subscription', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ endpoint, markets }) }).then((r) => {
    if (!r.ok) throw new Error(String(r.status))
  })

/** The server forgets this phone (an empty list), and the browser gives up its address for messages. */
async function stopNotifying() {
  const reg = await navigator.serviceWorker?.getRegistration()
  const sub = await reg?.pushManager?.getSubscription()
  if (!sub) return
  await tellServer(sub.endpoint, [])
  await sub.unsubscribe()
}
function drop(id: string) {
  unfollow(id)
  if (!Object.keys(followed()).length) stopNotifying().catch(() => {})
}

export function FollowButton({ market: m }: { market: Market }) {
  const { t } = useWords()
  const mine = useFollowed()
  const on = m.id in mine
  if (!on && Object.keys(mine).length >= MOST) return null
  return <button className="button" aria-pressed={on} onClick={() => (on ? drop(m.id) : follow(m))}><Icon name={on ? 'normal' : 'bell'} />{t(on ? 'follow.on' : 'follow.add')}</button>
}

type Here = { live: Map<string, Market>; stopped: Map<string, Stopped>; crops: string }

/** Followed markets of every crop, and what changed since each was last opened here. */
export function YourMarkets() {
  const { t } = useWords()
  const names = useNames()
  const mine = useFollowed()
  const [here, setHere] = useState<Here | null>(null)
  const crops = [...new Set(Object.keys(mine).map(cropOf))].sort().join()
  useEffect(() => {
    if (!crops) return
    let on = true
    const list = crops.split(',') as Crop[]
    Promise.all([Promise.all(list.map(loadIndex)), Promise.all(list.map((c) => loadStopped(c).catch(() => [])))]).then(
      ([pages, old]) => on && setHere({ crops, live: new Map(pages.flatMap((p) => p.markets.map((m) => [m.id, m]))), stopped: new Map(old.flat().map((m) => [m.id, m])) }),
      () => {}, // offline and never opened before: the list waits for the next visit
    )
    return () => {
      on = false
    }
  }, [crops])
  if (!crops || here?.crops !== crops) return null
  const rows = Object.entries(mine).flatMap(([id, was]) => {
    const m = here.live.get(id)
    const place = m ?? here.stopped.get(id)
    return place ? [{ id, place, price: m?.price, news: newsOf(was, m) }] : []
  })
  const order = { look: 0, stopped: 1, cleared: 2, price: 3, same: 4 }
  rows.sort((a, b) => order[a.news.kind] - order[b.news.kind])
  if (!rows.length) return null
  return (
    <section className="yours">
      <h3>{t('follow.title')}</h3>
      <ul>
        {rows.map(({ id, place, price, news }) => (
          <li key={id} className={news.kind}>
            <a href={`#/market/${id}`}>{names(place).main}</a> <span>{t(`crop.${cropOf(id)}` as Key)}</span> {price != null && <b>{kilo(price)}</b>}
            <small>{news.kind === 'price' ? `${news.change > 0 ? '+' : ''}${news.change}%. ${t('follow.was', { price: kilo(news.was) })}` : t(news.kind === 'same' ? 'follow.same' : `news.${news.kind}`)}</small>
          </li>
        ))}
      </ul>
      <Notify ids={rows.map((r) => r.id)} names={Object.fromEntries(rows.map((r) => [r.id, names(r.place).main]))} />
    </section>
  )
}

/** Where the service worker finds the reader's words and markets: it cannot read localStorage. Same name in public/sw.js. */
const FOR_WORKER = 'mandiscreen-follow'

/** Notifications need a server that sends them (server/push.py). Elsewhere there is only the note that the list stays here. */
function Notify({ ids, names }: { ids: string[]; names: Record<string, string> }) {
  const { t, lang } = useWords()
  const [key, setKey] = useState<string | null>(null)
  const [state, setState] = useState<'off' | 'on' | 'no'>('off')
  useEffect(() => {
    if (!('serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window)) return
    serverFeatures().then(async ({ push }) => {
      if (!push) return
      const reg = await navigator.serviceWorker.getRegistration()
      const has = await reg?.pushManager.getSubscription()
      setState(Notification.permission === 'denied' ? 'no' : has ? 'on' : 'off')
      setKey(push)
    }, () => {})
  }, [])

  const wanted = JSON.stringify({ ids: [...ids].sort(), lang })
  // Also runs when the list or the language changes, so the server and the worker always hold the present ones.
  useEffect(() => {
    if (state !== 'on' || !key) return
    const tell = async () => {
      const reg = await navigator.serviceWorker.ready
      const sub = (await reg.pushManager.getSubscription()) ?? (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key }))
      const box = await caches.open(FOR_WORKER)
      const before = (await (await box.match('/follow'))?.json().catch(() => null)) as { shown?: string } | null
      const { made } = (await (await fetch('/data/alerts.json')).json()) as { made: string }
      const texts = Object.fromEntries((['look', 'cleared', 'stopped', 'jump', 'any'] as const).map((k) => [k, t(`news.${k}`)]))
      await box.put('/follow', new Response(JSON.stringify({ names, texts, shown: before?.shown ?? made })))
      await tellServer(sub.endpoint, ids)
    }
    tell().catch(() => setState('off'))
    // eslint-disable-next-line react-hooks/exhaustive-deps -- wanted stands for ids, names and texts
  }, [state, key, wanted])

  const here = <p className="soft">{t('follow.note')}</p>
  if (!key) return here
  if (state === 'on')
    return (
      <>
        <p className="soft" role="status">{t('push.on')}</p>
        <button className="button" onClick={() => stopNotifying().then(() => setState('off'), () => {})}>{t('push.off')}</button>
      </>
    )
  if (state === 'no') return <>{here}<p className="soft">{t('push.no')}</p></>
  return <>{here}<button className="button" onClick={() => Notification.requestPermission().then((p) => setState(p === 'granted' ? 'on' : p === 'denied' ? 'no' : 'off'))}><Icon name="bell" />{t('push.ask')}</button></>
}
