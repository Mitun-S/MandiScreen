import { useState } from 'react'
import { Icon } from './Icon'
import { cropOf, kilo, rupees, type Market, type Spot, type Trip } from './data'
import { useWords, type Key } from './i18n'
import { useNames } from './sentences'
import { goTogether, NO_EXTRAS, type Stop } from './trip'

const SHOWN = 5
const EXTRAS = Object.keys(NO_EXTRAS) as (keyof typeof NO_EXTRAS)[]

/** One number of the trip. Empty counts as zero. */
export function TripNumber({ label, value, max, set, unit = 1, decimals }: { label: string; value: number; max: number; set: (n: number) => void; unit?: number; decimals?: boolean }) {
  return (
    <label>
      {label}
      <input type="number" inputMode={decimals ? 'decimal' : 'numeric'} min={0} max={max} step={decimals ? 'any' : 1} placeholder="0" value={(decimals ? value : Math.round(value * unit)) || ''} onChange={(e) => {
        const n = Math.min(max, Math.max(0, Number(e.target.value) || 0))
        set((decimals ? n : Math.round(n)) / unit)
      }} />
    </label>
  )
}

/** What the load leaves in hand at each market, after every cost the seller types in. Worked out on the phone; nothing is sent. */
export function TakeHome({ market, stops, trip, setTrip, origin, setOrigin }: { market: Market; stops: Stop<Market>[]; trip: Trip; setTrip: (t: Trip) => void; origin: Spot | null; setOrigin: (s: Spot | null) => void }) {
  const { t, day, lang } = useWords()
  const namesOf = useNames()
  const [all, setAll] = useState(false)
  // Decided once: the box must not fold shut while the last cost is being retyped.
  const [open] = useState(() => EXTRAS.some((k) => trip[k] > 0))
  const [note, setNote] = useState<Key | null>(null)
  const place = namesOf(market).main
  const best = stops.find((s) => !s.odd)
  const top = stops.slice(0, SHOWN)
  const own = stops.find((s) => s.market.id === market.id)
  // The market on screen is always in the list, so the others can be compared with it.
  const shown = all ? stops : own && !top.includes(own) ? [...top, own] : top
  const together = goTogether(stops, trip)
  const locate = () => {
    setNote(null)
    navigator.geolocation.getCurrentPosition(({ coords }) => setOrigin({ lat: coords.latitude, lon: coords.longitude }), () => setNote('take.denied'), { timeout: 10000, maximumAge: 600000 })
  }
  const field = (key: keyof Trip, label: Key, max: number, decimals = false) => <TripNumber label={t(label)} value={trip[key]} max={max} decimals={decimals} set={(n) => setTrip({ ...trip, [key]: n })} />
  const crop = cropOf(market.id)
  const word = lang === 'en' ? t(`crop.${crop}`).toLowerCase() : t(`crop.${crop}`)
  const message = together && `${t('take.message', { bags: trip.bags, crop: word, market: namesOf(together.stop.market).main, km: together.stop.km, price: kilo(together.stop.price), date: day(together.stop.date), total: together.total })} ${location.origin}/#/market/${together.stop.market.id}`

  return (
    <section className="panel take" id="take">
      <h3 tabIndex={-1}>{t('take.title')}</h3>
      <div className="take-from">
        <p className="soft">{origin ? t('take.here') : t('take.from', { place })}</p>
        {origin
          ? <button className="button" onClick={() => setOrigin(null)}>{t('take.back', { place })}</button>
          : 'geolocation' in navigator && <button className="button" onClick={locate}><Icon name="near" />{t('take.locate')}</button>}
        {note && <p className="note" role="status">{t(note)}</p>}
      </div>
      <div className="trip"><Icon name="truck" />{field('bags', 'better.load', 500)}{field('perKm', 'better.cost', 500)}</div>
      <details open={open}>
        <summary>{t('take.costs')}</summary>
        <div className="trip extras">
          {field('loading', 'take.loading', 1000)}
          {field('weighing', 'take.weighing', 1000)}
          {field('commission', 'take.commission', 30, true)}
          {field('other', 'take.other', 100000)}
        </div>
      </details>
      <div aria-live="polite">
        {!stops.length || trip.bags <= 0
          ? <p>{t(stops.length ? 'take.empty' : 'take.none')}</p>
          : best && best.hand > 0
            ? <p className="take-best"><Icon name="normal" /><span>{t('take.best', { market: namesOf(best.market).main, price: rupees(best.hand) })}</span></p>
            : <p className="take-best loss"><Icon name="look" /><span>{t(stops.some((s) => s.hand > 0) ? 'take.doubt' : 'take.loss')}</span></p>}
      </div>
      {stops.length > 0 && trip.bags > 0 && (
        <ul className="better stops">
          {shown.map((s) => (
            <li key={s.market.id} className={s.market.id === market.id ? 'own' : undefined}>
              <a href={`#/market/${s.market.id}`}>{namesOf(s.market).main}</a>
              <b className={s.hand <= 0 ? 'loss' : s.odd ? 'odd' : undefined}>{s.hand > 0 ? t('take.hand', { price: rupees(s.hand) }) : t('take.lose', { price: rupees(-s.hand) })}</b>
              <p>
                <span>{t('price.kilo', { price: kilo(s.price) })}, {day(s.date, false)}{s.km > 0 && ` \u00b7 ${t('better.km', { n: s.km })}`}</span>
                {s.floor != null && s.floor > 0 && <span>{t('take.floor', { price: kilo(s.floor) })}</span>}
              </p>
              {s.odd && <small className="odd">{t('take.doubt')}</small>}
            </li>
          ))}
        </ul>
      )}
      {trip.bags > 0 && !all && stops.length > shown.length && <button className="button all" onClick={() => setAll(true)}>{t('take.all', { n: stops.length })}</button>}
      {together && (
        <div className="next together">
          <b>{t('take.together')}</b>
          <p>{t('take.together.says', { total: together.total, market: namesOf(together.stop.market).main, hand: rupees(together.hand), more: rupees(together.more), rest: together.total - trip.bags })}</p>
          <a className="button main" target="_blank" rel="noreferrer" href={`https://wa.me/?text=${encodeURIComponent(message!)}`}><Icon name="share" />{t('take.ask')}</a>
        </div>
      )}
      <p className="soft">{EXTRAS.every((k) => !trip[k]) && `${t('take.only')} `}{t('take.note')}</p>
    </section>
  )
}
