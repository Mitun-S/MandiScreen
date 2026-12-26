import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react'
import { BuyCard, PatternCard, PriceCard, SellCard } from './Cards'
import { CaseBox } from './CaseBox'
import { Actions, OtherReasons } from './Extra'
import { FollowButton, YourMarkets } from './Follow'
import { CropSwitch } from './Crops'
import { Finder, RoleSwitch } from './Finder'
import { Gone } from './Gone'
import { Icon } from './Icon'
import { History, Legend } from './History'
import { Slip } from './Slip'
import { TakeHome } from './TakeHome'
import { Why } from './Why'
import { livePrice, load, loadStopped, newerPrices, sellerStops, spotOf, storyMarket, usualTrip, type Crop, type Index, type LivePrice, type Market, type Role, type Series, type Spot, type Trip } from './data'
import { inHand, NO_EXTRAS, roadKm } from './trip'
import { markSeen } from './followed'
import { useWords, type Key } from './i18n'
import { useNames, useWhere } from './sentences'

// Loaded when opened; src/main.tsx fetches it later for use without a connection. If the file is gone, only this box says so.
const Bill = lazy(() => import('./Bill').then((m) => ({ default: m.Bill })).catch(() => ({ default: NoBill })))
function NoBill() {
  return <p role="status">{useWords().t('error.load')}</p>
}

/** A closed box with one button: most visitors come for the price, not for a bill. */
function BillBox({ market }: { market: Market }) {
  const { t } = useWords()
  const [open, setOpen] = useState(false)
  return (
    <section className="panel" id="bill">
      <h3>{t('bill.title')}</h3>
      <p className="soft">{t('bill.sub')}</p>
      {open
        ? <Suspense fallback={<p className="wait" role="status" />}><Bill market={market} /></Suspense>
        : <button className="button" onClick={() => setOpen(true)}><Icon name="ask" />{t('bill.open')}</button>}
    </section>
  )
}

/** Loads something for one market and forgets it when the market changes. */
function useFor<T>(id: string, get: (id: string) => Promise<T>) {
  const [got, setGot] = useState<{ id: string; value: T | null } | null>(null)
  useEffect(() => {
    let on = true
    get(id).then((value) => on && setGot({ id, value }), () => on && setGot({ id, value: null }))
    return () => {
      on = false
    }
  }, [id, get])
  return got?.id === id ? { done: true, value: got.value } : { done: false, value: null }
}

const getSeries = (id: string) => load<Series>(`/data/series/${id}.json`)
/** Today's price, if the market has reported one since our last download (server, or the build's today.json). The page works without it. */
const getLive = livePrice

/** The 25 prices that were judged, or simply the newest 25. */
function recentOf(m: Market, s: Series) {
  const end = m.block ? s.d.findLastIndex((d) => d <= m.block!.to) + 1 : s.d.length
  const start = m.block ? s.d.findIndex((d) => d >= m.block!.from) : Math.max(0, end - 25)
  return { p: s.p.slice(start, end), n: s.n.slice(start, end) }
}

const TRIP = 'mandiscreen-trip'
/** A seller's own load and costs, kept on this phone. Where they are is never kept. */
function savedTrip(): { role: Role; trip: Trip } | null {
  try {
    const x = JSON.parse(localStorage.getItem(TRIP) ?? 'null') as Partial<Trip> | null
    const trip = { bags: 10, perKm: 25, ...NO_EXTRAS, ...x }
    return x && Object.values(trip).every((n) => Number.isFinite(n) && n >= 0) ? { role: 'sell', trip } : null
  } catch {
    return null
  }
}

export function Check({ index, id, role, setRole, crop, crops, setCrop }: { index: Index; id?: string; role: Role; setRole: (r: Role) => void; crop: Crop; crops: readonly Crop[]; setCrop: (c: Crop) => void }) {
  const { t, lang, day } = useWords()
  const [start] = useState(() => storyMarket(index))
  const word = (c: Crop) => (lang === 'en' ? t(`crop.${c}` as Key).toLowerCase() : t(`crop.${c}` as Key))
  const [chosen, setTrip] = useState<{ role: Role; trip: Trip } | null>(savedTrip)
  const [origin, setOrigin] = useState<Spot | null>(null)
  const [today, setToday] = useState<Record<string, LivePrice>>({})
  useEffect(() => {
    newerPrices().then(setToday)
  }, [])
  const live = index.markets.find((x) => x.id === id)
  // Not in the live list: it may have stopped reporting. Anything else opens the usual first market.
  const lost = useFor(id && !live ? id : '', useCallback((x: string) => (x ? loadStopped(crop).then((all) => all.find((s) => s.id === x) ?? null) : Promise.resolve(null)), [crop]))
  const m = live ?? start
  const trip = chosen?.role === role ? chosen.trip : usualTrip(m.kind, role)
  const pickTrip = (trip: Trip) => {
    setTrip({ role, trip })
    try {
      if (role === 'sell') localStorage.setItem(TRIP, JSON.stringify(trip))
    } catch {
      // Private browsing: the numbers last until the page is closed.
    }
  }
  const stops = useMemo(() => (role === 'sell' ? sellerStops(m, index.markets, trip, origin, today) : []), [role, m, index, trip, origin, today])
  const spot = spotOf(m)
  // The market on screen may have no price from this week; its last one is then the comparison.
  const home = stops.find((s) => s.market.id === m.id)?.hand ?? inHand(m.price, origin && spot ? roadKm(origin, spot) : 0, trip)
  const series = useFor(m.id, getSeries)
  const newer = useFor(lost.value?.id ?? m.id, getLive).value
  const names = useNames()(m)
  const where = useWhere()
  useEffect(() => {
    if (live) markSeen(live)
  }, [live])
  const types = index.markets.filter((x) => x.place === m.place)

  return (
    <main className="check">
      <section className="hero">
        <div>
          <h1>{crop === 'onion' ? t('hero.title') : t('hero.crop', { crop: word(crop) })}</h1>
          <p>{crop === 'onion' ? t('hero.sub', { n: index.totals.markets }) : t('hero.sub.crop', { n: index.totals.markets, s: index.states.filter((x) => x.markets > 0).length })} · {t('foot.saved', { date: day(index.asOf) })}</p>
        </div>
        <RoleSwitch role={role} setRole={setRole} />
        <CropSwitch crop={crop} crops={crops} setCrop={setCrop} />
        <Finder index={index} crop={crop} current={lost.value ?? m} />
      </section>
      <YourMarkets />
      {id && !live && !lost.done ? <p className="wait" role="status" /> : lost.value ? <Gone market={lost.value} all={index.markets} now={newer} /> : <>

      <section className="market">
        <div>
          <h2>{names.main}{names.other && <span>{names.other}</span>}</h2>
          <p>{where.kind(m)} · {where.full(m)}{types.length < 2 && ` · ${t(`onion.${m.onion}`)}`}</p>
        </div>
        <FollowButton market={m} />
        {types.length > 1 && (
          <div className="switch plain" role="group">
            {types.map((x) => <button key={x.id} aria-pressed={x.id === m.id} onClick={() => (location.hash = `#/market/${x.id}`)}>{t(`onion.${x.onion}`)}</button>)}
          </div>
        )}
      </section>

      {crop !== 'onion' && m.days < 30 && <p className="crop-note">{t('crop.note', { crop: word(crop), n: m.days })}</p>}
      <div className="cards">
        <PriceCard market={m} role={role} live={newer?.price && newer.date && newer.date > m.date ? { price: newer.price, date: newer.date } : null} />
        <PatternCard market={m} index={index} recent={series.value && recentOf(m, series.value)} />
        {role === 'sell' ? <SellCard market={m} stops={stops} home={home} trip={trip} /> : <BuyCard market={m} index={index} trip={trip} setTrip={pickTrip} />}
      </div>
      {role === 'sell' && <TakeHome key={m.kind} market={m} stops={stops} trip={trip} setTrip={pickTrip} origin={origin} setOrigin={setOrigin} />}
      {role === 'sell' && <BillBox key={m.id} market={m} />}

      <section className="panel">
        <h3>{t('chart.title')}</h3>
        <Legend market={m} />
        {series.value ? <History market={m} series={series.value} /> : <div className="history wait">{series.done && t('error.load')}</div>}
      </section>

      <Why market={m} index={index} />
      <CaseBox market={m} />

      <div className="two">
        <OtherReasons market={m} />
        <Actions key={m.id} market={m} role={role} />
      </div>
      <Slip market={m} asOf={index.asOf} role={role} series={series.value} />
      </>}
    </main>
  )
}
