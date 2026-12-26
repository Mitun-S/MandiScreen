import { lazy, Suspense, useEffect, useState } from 'react'
import { Check } from './Check'
import { cropOf, CROPS, load, loadIndex, type Crop, type Index, type Role } from './data'
import { currentId } from './names'
import { LANGUAGES, useWords, type Key, type Lang } from './i18n'

type Page = 'check' | 'map' | 'how'

// Loaded when opened, so the first price arrives sooner. src/main.tsx fetches both later, for use without a connection.
const MapPage = lazy(() => import('./MapPage').then((m) => ({ default: m.MapPage })).catch(gone))
const How = lazy(() => import('./How').then((m) => ({ default: m.How })).catch(gone))
/** A page left open while a new version is published asks for a file that is gone. One reload gets the new version; if that does not help, say so. */
function gone() {
  if (navigator.onLine && sessionStorage.getItem('reloaded') !== import.meta.url) {
    sessionStorage.setItem('reloaded', import.meta.url)
    location.reload()
  }
  return { default: NotLoaded }
}
function NotLoaded() {
  return <main><p className="wait" role="status">{useWords().t('error.load')}</p></main>
}

const isCrop = (x: string): x is Crop => (CROPS as readonly string[]).includes(x)
/** #/tomato, #/map/tomato; onion needs no name. */
const hrefOf = (page: 'check' | 'map', crop: Crop) => `#/${[page === 'map' && 'map', crop !== 'onion' && crop].filter(Boolean).join('/')}`

/** Reads the address. Links shared before tonight's version (#/mandi/yeola, #/all, #/test) still work. No crop means: keep the one on screen. */
function readRoute(): { page: Page; id?: string; crop?: Crop } {
  const [page, raw = ''] = location.hash.replace(/^#\/?/, '').split('/')
  let id = raw
  try {
    id = decodeURIComponent(raw)
  } catch {
    // A broken address like %E0 simply matches no market.
  }
  if (page === 'map' || page === 'all') return { page: 'map', crop: isCrop(id) ? id : 'onion' }
  if (page === 'how' || page === 'test') return { page: 'how' }
  if (isCrop(page)) return { page: 'check', crop: page }
  const market = currentId(page === 'mandi' ? `mh-${id}` : id)
  return { page: 'check', id: market, crop: cropOf(market) }
}

const savedRole = (): Role => {
  try {
    return localStorage.getItem('role') === 'buy' ? 'buy' : 'sell'
  } catch {
    return 'sell'
  }
}

export default function App() {
  const { t, lang, setLang, day } = useWords()
  const [route, setRoute] = useState(readRoute)
  const [role, setRole] = useState<Role>(savedRole)
  const [crop, setCrop] = useState<Crop>(() => readRoute().crop ?? 'onion')
  const [indexes, setIndexes] = useState<Partial<Record<Crop, Index | 'failed'>>>({})
  const [crops, setCrops] = useState<readonly Crop[]>(CROPS)
  const [online, setOnline] = useState(navigator.onLine)

  useEffect(() => {
    const go = () => {
      const next = readRoute()
      // A link to a tomato market opens the tomato screens.
      if (next.crop) setCrop(next.crop)
      setRoute((was) => {
        if (was.page !== next.page) scrollTo(0, 0)
        return next
      })
    }
    addEventListener('hashchange', go)
    const net = () => setOnline(navigator.onLine)
    addEventListener('online', net)
    addEventListener('offline', net)
    loadIndex('onion').then((i) => setIndexes((x) => ({ ...x, onion: i })), () => setIndexes((x) => ({ ...x, onion: 'failed' })))
    // Only crops with prices keep their button. All four are there from the start, so the page does not jump.
    load<{ crops: { id: Crop }[] }>('/data/crops/available.json').then((a) => setCrops(['onion', ...a.crops.map((c) => c.id)]), () => {})
    return () => {
      removeEventListener('hashchange', go)
      removeEventListener('online', net)
      removeEventListener('offline', net)
    }
  }, [])

  const tab = (page: Page, href: string, label: Key) => <a href={href} aria-current={route.page === page ? 'page' : undefined}>{t(label)}</a>
  useEffect(() => {
    if (crop !== 'onion') loadIndex(crop).then((i) => setIndexes((x) => ({ ...x, [crop]: i })), () => setIndexes((x) => ({ ...x, [crop]: 'failed' })))
  }, [crop])
  // The browser tab and shared links name the crop being checked, in the chosen language.
  useEffect(() => {
    const name = t(`crop.${crop}` as Key)
    const asked = crop === 'onion' ? t('hero.title') : t('hero.crop', { crop: lang === 'en' ? name.toLowerCase() : name })
    document.title = `MandiScreen: ${lang === 'en' ? asked.charAt(0).toLowerCase() + asked.slice(1) : asked}`
  }, [crop, lang, t])
  const pickCrop = (page: 'check' | 'map') => (c: Crop) => {
    location.hash = hrefOf(page, c)
  }
  const pickRole = (r: Role) => {
    setRole(r)
    try {
      localStorage.setItem('role', r)
    } catch {
      // Private browsing: the choice holds until the page is closed.
    }
  }
  const index = indexes[crop] ?? null
  const ready = index && index !== 'failed' ? index : null
  const onion = indexes.onion && indexes.onion !== 'failed' ? indexes.onion : null

  return (
    <div className="app">
      <header className="masthead">
        <a className="logo" href={hrefOf('check', crop)}><img src="/favicon.svg" alt="" width="30" height="30" />MandiScreen</a>
        <nav>
          {tab('check', hrefOf('check', crop), 'nav.check')}
          {tab('map', hrefOf('map', crop), 'nav.map')}
          {tab('how', '#/how', 'nav.how')}
        </nav>
        <select className="language" aria-label="Language" value={lang} onChange={(e) => setLang(e.target.value as Lang)}>
          {Object.entries(LANGUAGES).map(([code, name]) => <option key={code} value={code} lang={code}>{name}</option>)}
        </select>
      </header>
      {!online && <p className="offline" role="status">{t('offline.note')}</p>}
      <Suspense fallback={<main><p className="wait" role="status" /></main>}>
      {!ready ? (
        <main><p className="wait" role="status">{index === 'failed' && t('error.load')}</p></main>
      ) : route.page === 'map' ? (
        <MapPage key={crop} index={ready} crop={crop} crops={crops} setCrop={pickCrop('map')} />
      ) : route.page === 'how' ? (
        onion ? <How index={onion} /> : <main><p className="wait" role="status" /></main>
      ) : (
        <Check key={crop} index={ready} id={route.id} role={role} setRole={pickRole} crop={crop} crops={crops} setCrop={pickCrop('check')} />
      )}
      </Suspense>
      {ready && (
        <footer className="foot">
          <a href="https://www.data.gov.in/resource/variety-wise-daily-market-prices-data-commodity">{t('foot.source')}</a> · {t('foot.saved', { date: day(ready.asOf) })} · {t('foot.notgov')}
        </footer>
      )}
    </div>
  )
}
