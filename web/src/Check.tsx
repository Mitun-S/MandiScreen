import { useEffect, useState } from 'react'
import { BetterCard, PatternCard, PriceCard } from './Cards'
import { Actions, OtherReasons } from './Extra'
import { Finder, RoleSwitch } from './Finder'
import { History, Legend } from './History'
import { Slip } from './Slip'
import { CROPS, load, storyMarket, type Crop, type Index, type Market, type Role, type Series, type Trip } from './data'
import { useWords, type Key } from './i18n'
import { useNames, useWhere } from './sentences'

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
/** Today's price, if the market has reported one since our last download. The page works without it. */
const getLive = async (id: string) => (await (await fetch(`/api/live?market=${id}`)).json()) as { price?: number; date?: string }

/** The 25 prices that were judged, or simply the newest 25. */
function recentOf(m: Market, s: Series) {
  const end = m.block ? s.d.findLastIndex((d) => d <= m.block!.to) + 1 : s.d.length
  const start = m.block ? s.d.findIndex((d) => d >= m.block!.from) : Math.max(0, end - 25)
  return { p: s.p.slice(start, end), n: s.n.slice(start, end) }
}

export function Check({ index, id, role, setRole, crop, crops, setCrop }: { index: Index; id?: string; role: Role; setRole: (r: Role) => void; crop: Crop; crops: Crop[]; setCrop: (c: Crop) => void }) {
  const { t, lang } = useWords()
  const [start] = useState(() => storyMarket(index))
  const word = (c: Crop) => (lang === 'en' ? t(`crop.${c}` as Key).toLowerCase() : t(`crop.${c}` as Key))
  const [chosen, setTrip] = useState<Trip | null>(null)
  const m = index.markets.find((x) => x.id === id) ?? start
  // A farmer at an Uzhavar Sandhai brings a small load; wholesale loads are bigger. Either can be changed.
  const trip = chosen ?? { bags: m.kind === 'farmers' ? 2 : 10, perKm: 25 }
  const series = useFor(m.id, getSeries)
  const live = useFor(m.id, getLive).value
  const names = useNames()(m)
  const where = useWhere()
  const types = index.markets.filter((x) => x.place === m.place)

  return (
    <main className="check">
      <section className="hero">
        <div>
          <h1>{crop === 'onion' ? t('hero.title') : t('hero.crop', { crop: word(crop) })}</h1>
          <p>{crop === 'onion' ? t('hero.sub', { n: index.totals.markets }) : t('hero.sub.crop', { n: index.totals.markets, s: index.states.filter((x) => x.markets > 0).length })}</p>
        </div>
        <RoleSwitch role={role} setRole={setRole} />
        {crops.length > 1 && <div className="switch crops" role="group" aria-label={t('crop.pick')}>
          {CROPS.filter((c) => crops.includes(c)).map((c) => <button key={c} aria-pressed={c === crop} onClick={() => setCrop(c)}>{t(`crop.${c}` as Key)}</button>)}
        </div>}
        <Finder index={index} current={m} />
      </section>

      <section className="market">
        <div>
          <h2>{names.main}{names.other && <span>{names.other}</span>}</h2>
          <p>{where.kind(m)} · {where.full(m)}{types.length < 2 && ` · ${t(`onion.${m.onion}`)}`}</p>
        </div>
        {types.length > 1 && (
          <div className="switch plain" role="group">
            {types.map((x) => <button key={x.id} aria-pressed={x.id === m.id} onClick={() => (location.hash = `#/market/${x.id}`)}>{t(`onion.${x.onion}`)}</button>)}
          </div>
        )}
      </section>

      {crop !== 'onion' && <p className="crop-note">{t('crop.note', { crop: word(crop) })}</p>}
      <div className="cards">
        <PriceCard market={m} role={role} live={live?.price && live.date && live.date > m.date ? live.price : null} />
        <PatternCard market={m} index={index} recent={series.value && recentOf(m, series.value)} />
        <BetterCard market={m} index={index} role={role} trip={trip} setTrip={setTrip} />
      </div>

      <section className="panel">
        <h3>{t('chart.title')}</h3>
        <Legend market={m} />
        {series.value ? <History market={m} series={series.value} /> : <div className="history wait">{series.done && t('error.load')}</div>}
      </section>

      <div className="two">
        <OtherReasons market={m} />
        <Actions key={m.id} market={m} />
      </div>
      <Slip market={m} asOf={index.asOf} role={role} series={series.value} />
    </main>
  )
}
