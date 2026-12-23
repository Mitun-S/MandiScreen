import { useEffect, useState } from 'react'
import { Check } from './Check'
import { How } from './How'
import { MapPage } from './MapPage'
import { cropOf, load, type Crop, type Index, type Role } from './data'
import { currentId } from './names'
import { LANGUAGES, useWords, type Key, type Lang } from './i18n'

type Page = 'check' | 'map' | 'how'

/** Reads the address. Links shared before tonight's version (#/mandi/yeola, #/all, #/test) still work. */
function readRoute(): { page: Page; id?: string } {
  const [page, raw = ''] = location.hash.replace(/^#\/?/, '').split('/')
  let id = raw
  try {
    id = decodeURIComponent(raw)
  } catch {
    // A broken address like %E0 simply matches no market.
  }
  if (page === 'map' || page === 'all') return { page: 'map' }
  if (page === 'how' || page === 'test') return { page: 'how' }
  return { page: 'check', id: currentId(page === 'mandi' ? `mh-${id}` : id) }
}

export default function App() {
  const { t, lang, setLang, day } = useWords()
  const [route, setRoute] = useState(readRoute)
  const [role, setRole] = useState<Role>('sell')
  const [crop, setCrop] = useState<Crop>(() => cropOf(readRoute().id))
  const [indexes, setIndexes] = useState<Partial<Record<Crop, Index | 'failed'>>>({})
  const [crops, setCrops] = useState<Crop[]>(['onion'])
  const [online, setOnline] = useState(navigator.onLine)

  useEffect(() => {
    const go = () => {
      const next = readRoute()
      // A link to a tomato market opens the tomato screens.
      if (next.page === 'check' && next.id) setCrop(cropOf(next.id))
      setRoute((was) => {
        if (was.page !== next.page) scrollTo(0, 0)
        return next
      })
    }
    addEventListener('hashchange', go)
    const net = () => setOnline(navigator.onLine)
    addEventListener('online', net)
    addEventListener('offline', net)
    load<Index>('/data/index.json').then((i) => setIndexes((x) => ({ ...x, onion: i })), () => setIndexes((x) => ({ ...x, onion: 'failed' })))
    // Only crops with prices get a button.
    load<{ crops: { id: Crop }[] }>('/data/crops/available.json').then((a) => setCrops(['onion', ...a.crops.map((c) => c.id)]), () => {})
    return () => {
      removeEventListener('hashchange', go)
      removeEventListener('online', net)
      removeEventListener('offline', net)
    }
  }, [])

  const tab = (page: Page, href: string, label: Key) => <a href={href} aria-current={route.page === page ? 'page' : undefined}>{t(label)}</a>
  useEffect(() => {
    if (crop !== 'onion') load<Index>(`/data/crops/${crop}.json`).then((i) => setIndexes((x) => ({ ...x, [crop]: i })), () => setIndexes((x) => ({ ...x, [crop]: 'failed' })))
  }, [crop])
  // The browser tab and shared links name the crop being checked, in the chosen language.
  useEffect(() => {
    const name = t(`crop.${crop}` as Key)
    const asked = crop === 'onion' ? t('hero.title') : t('hero.crop', { crop: lang === 'en' ? name.toLowerCase() : name })
    document.title = `MandiScreen: ${lang === 'en' ? asked.charAt(0).toLowerCase() + asked.slice(1) : asked}`
  }, [crop, lang, t])
  const pickCrop = (c: Crop) => {
    setCrop(c)
    if (location.hash !== '#/') location.hash = '#/'
  }
  const index = indexes[crop] ?? null
  const ready = index && index !== 'failed' ? index : null
  const onion = indexes.onion && indexes.onion !== 'failed' ? indexes.onion : null

  return (
    <div className="app">
      <header className="masthead">
        <a className="logo" href="#/"><img src="/favicon.svg" alt="" width="30" height="30" />MandiScreen</a>
        <nav>
          {tab('check', '#/', 'nav.check')}
          {tab('map', '#/map', 'nav.map')}
          {tab('how', '#/how', 'nav.how')}
        </nav>
        <select className="language" aria-label="Language" value={lang} onChange={(e) => setLang(e.target.value as Lang)}>
          {Object.entries(LANGUAGES).map(([code, name]) => <option key={code} value={code} lang={code}>{name}</option>)}
        </select>
      </header>
      {!online && <p className="offline" role="status">{t('offline.note')}</p>}
      {!ready ? (
        <main><p className="wait" role="status">{index === 'failed' && t('error.load')}</p></main>
      ) : route.page === 'map' ? (
        <MapPage key={crop} index={ready} crop={crop} crops={crops} setCrop={setCrop} />
      ) : route.page === 'how' ? (
        onion ? <How index={onion} /> : <main><p className="wait" role="status" /></main>
      ) : (
        <Check key={crop} index={ready} id={route.id} role={role} setRole={setRole} crop={crop} crops={crops} setCrop={pickCrop} />
      )}
      {ready && (
        <footer className="foot">
          <a href="https://www.data.gov.in/resource/variety-wise-daily-market-prices-data-commodity">{t('foot.source')}</a> · {t('foot.saved', { date: day(ready.asOf) })} · {t('foot.notgov')}
        </footer>
      )}
    </div>
  )
}
