import type { ReactNode } from 'react'
import { indiaToday } from './age'
import { Icon, type IconName } from './Icon'
import { Lines } from './Lines'
import { Meter } from './Meter'
import { cropOf, betterNearby, isFlagged, kilo, rupees, toneOf, verdictOf, type Flag, type Index, type Market, type Role, type Series, type Trip } from './data'
import { TripNumber } from './TakeHome'
import type { Stop } from './trip'
import { useWords } from './i18n'
import { flagKey, questionKey, useGapText, useNames, usePatternText, useReasons, VERDICT } from './sentences'

const FLAG_TONE: Record<Flag, string> = { look: 'bad', repeat: 'bad', stale: 'bad', normal: 'good', weak: 'plain' }

export function Badge({ tone, icon, children }: { tone: string; icon: IconName; children: ReactNode }) {
  return <span className={`badge ${tone}`}><Icon name={icon} />{children}</span>
}

export function VerdictBadge({ market, role }: { market: Market; role: Role }) {
  const { t } = useWords()
  const v = verdictOf(market)
  return <Badge tone={toneOf(v, role)} icon={v}>{t(VERDICT[v])}</Badge>
}

export function FlagBadge({ flag, kind = 'wholesale' }: { flag: Flag; kind?: Market['kind'] }) {
  const { t } = useWords()
  return <Badge tone={FLAG_TONE[flag]} icon={flag}>{t(flagKey(kind, flag))}</Badge>
}

function Card({ n, question, hint, children }: { n: number; question: string; hint: string; children: ReactNode }) {
  return (
    <section className="card">
      <h3><i>{n}</i><span>{question}<small>{hint}</small></span></h3>
      {children}
    </section>
  )
}

/** A buyer can do what a seller cannot: buy more today and keep it, if the crop keeps. "Usually" needs 6 times in 10. */
function Advice({ market: m }: { market: Market }) {
  const { t } = useWords()
  const v = verdictOf(m)
  const clear = !!m.next && m.next.better / m.next.n >= 0.6
  return (
    <>
      <b>{t('next.title.buy')}</b>
      <p><strong>{t(v === 'fair' ? 'buy.fair' : clear && m.next ? `buy.${m.next.kind}` : 'buy.unsure')}</strong> {t(`buy.keep.${cropOf(m.id)}`)}</p>
    </>
  )
}
const StockUp = ({ market }: { market: Market }) => <div className="next"><Advice market={market} /></div>

/** What happened the last times this market's price was this unusual. The past, not a forecast. */
function NextTime({ market: m, role }: { market: Market; role: Role }) {
  const { t } = useWords()
  const x = m.next
  if (!x) return role === 'buy' ? <StockUp market={m} /> : null
  const change = `${x.median > 0 ? '+' : ''}${Math.round(x.median)}`
  return (
    <div className="next">
      {role === 'sell' ? <b>{t('next.title.sell')}</b> : <Advice market={m} />}
      <p>{t(`next.${x.kind}${x.from === 'state' ? '.state' : ''}`, { n: x.n, k: x.better })}</p>
      <div className="dots" role="img" aria-label={`${x.better} / ${x.n}`}>{Array.from({ length: Math.min(x.n, 40) }, (_, i) => <i key={i} className={i < Math.round((x.better / x.n) * Math.min(x.n, 40)) ? 'on' : ''} />)}</div>
      <small>{t('next.median', { n: change })}. {t(m.onion === 'big' || m.onion === 'small' ? 'next.note' : 'next.note.crop')}</small>
    </div>
  )
}

export function PriceCard({ market: m, role, live }: { market: Market; role: Role; live: { price: number; date: string } | null }) {
  const { t, rich, day } = useWords()
  const gapText = useGapText()
  const usual = Math.round(Math.abs(m.usualGapPct ?? 0))
  const widest = Math.max(m.price, m.near ?? 0)
  // 4rem stays free for the number, so both bars shrink by the same share and their lengths compare honestly.
  const bar = (price: number) => ({ width: `calc((100% - 4rem) * ${(price / widest).toFixed(3)})` })
  return (
    <Card n={1} question={t(role === 'sell' ? 'q1.sell' : 'q1.buy')} hint={t('q1.hint')}>
      <VerdictBadge market={m} role={role} />
      <p className="big">{rich('price.kilo', { price: <b key="p">{kilo(m.price)}</b> })}</p>
      {m.near != null && (
        <>
          <p className="gap">
            {gapText(m)}
            {m.usualGapPct != null && <small>{usual ? t(m.usualGapPct < 0 ? 'usual.below' : 'usual.above', { n: usual }) : t('usual.same')}</small>}
          </p>
          <dl className="pair">
            <dt>{t('chart.this')}</dt>
            <dd><i className="this" style={bar(m.price)} /><span>{kilo(m.price)}</span></dd>
            <dt>{t('chart.near')}</dt>
            <dd><i className="near" style={bar(m.near)} /><span>{kilo(m.near)}</span></dd>
          </dl>
        </>
      )}
      <p className="soft">
        {t('price.quintal', { price: rupees(m.price) })}. {t('price.date', { date: day(m.date) })}.
      </p>
      {live != null && (
        <p className="fresh">
          {/* "today" only when it is: a static site's price comes from its last build (web/scripts/today.ts) */}
          {live.date === indiaToday()
            ? t('price.today', { price: t('price.kilo', { price: kilo(live.price) }) })
            : t('price.newOn', { date: day(live.date, false), price: t('price.kilo', { price: kilo(live.price) }) })}
        </p>
      )}
      {live != null && live.price !== m.price && <p className="soft">{t('price.basis', { date: day(m.date, false) })}</p>}
      {m.daysOld > 7 && <p className="stale">{t('price.old', { n: m.daysOld })}</p>}
      <NextTime market={m} role={role} />
    </Card>
  )
}

/** Wholesale: has the price gone quiet, as it would with a ring? Farmers' market: is the posted price up to date? */
export function PatternCard({ market: m, index, recent }: { market: Market; index: Index; recent: Pick<Series, 'p' | 'n'> | null }) {
  const { t } = useWords()
  const reasons = useReasons()(m)
  const says = usePatternText()(m)
  const name = t(questionKey(m))
  const board = m.kind === 'farmers'
  return (
    <Card n={2} question={name} hint={t(board ? 'q2.board.hint' : 'q2.hint')}>
      <FlagBadge flag={m.flag} kind={m.kind} />
      {/* A repeated price is judged by counting repeats, so the meter would only confuse. */}
      {says && m.flag !== 'repeat' && (
        <>
          {board ? (
            <Meter value={Math.abs(m.drift ?? 0)} limit={index.boardLimit} limitAt={50} max={index.boardLimit * 2} over={isFlagged(m)} name={name} says={says} ends={[t('board.ok'), t('board.far')]} />
          ) : (
            <Meter value={m.quiet!} limit={index.quietLimit} name={name} says={says} ends={[t('quiet.usual'), t('quiet.unusual')]} />
          )}
          <p className="gap">{says}</p>
        </>
      )}
      <div className="recent">
        {recent && recent.p.length > 4 && <Lines price={recent.p} near={recent.n} label={`${t('chart.judged')}: ${t('chart.this')}, ${t('chart.near')}`} />}
      </div>
      {reasons.slice(0, 2).map((r) => <p key={r}>{r}</p>)}
      {board ? !isFlagged(m) && <p className="soft">{t('board.explain')}</p> : isFlagged(m) && <p className="soft">{t('why.notproof')}</p>}
    </Card>
  )
}

/** Goes to the panel, for the eye and for the keyboard. */
function toTakeHome() {
  const panel = document.getElementById('take')
  panel?.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
  panel?.querySelector('h3')?.focus({ preventScroll: true })
}

/** For a seller: who leaves more in hand than the market on screen, by the same sum as "What will I take home?" below. */
export function SellCard({ market, stops, home, trip }: { market: Market; stops: Stop<Market>[]; /** in hand at the market on screen */ home: number; trip: Trip }) {
  const { t } = useWords()
  const namesOf = useNames()
  const better = stops.filter((s) => !s.odd && s.market.id !== market.id && s.hand > Math.max(0, home)).slice(0, 3)
  const dearer = stops.some((s) => !s.odd && s.market.id !== market.id && s.price > market.price)
  return (
    <Card n={3} question={t('q3')} hint={t('q3.hint')}>
      {better.length > 0 ? (
        <>
          <p className="soft">{t('better.sell')}</p>
          <ul className="better">
            {better.map((s) => (
              <li key={s.market.id}>
                <a href={`#/market/${s.market.id}`}>{namesOf(s.market).main}</a>
                <b>{kilo(s.price)}</b>
                <p><span>{t('better.km', { n: s.km })}</span><strong>{t('take.gain', { price: rupees(s.hand - home) })}</strong></p>
              </li>
            ))}
          </ul>
          {market.kind === 'farmers' && <p className="soft">{t('better.card')}</p>}
        </>
      ) : <p>{t(dearer ? 'better.loss' : 'better.none')}</p>}
      <p className="soft">{t('take.basis', { n: trip.bags, price: rupees(trip.perKm) })}</p>
      <button className="button" onClick={toTakeHome}><Icon name="truck" />{t('take.open')}</button>
    </Card>
  )
}

/** For a buyer: who is cheaper once transport is paid. */
export function BuyCard({ market, index, trip, setTrip }: { market: Market; index: Index; trip: Trip; setTrip: (t: Trip) => void }) {
  const { t } = useWords()
  const namesOf = useNames()
  const found = betterNearby(market, index.markets, 'buy', trip)
  // A better price that transport eats up is not a better price.
  const better = found.filter((x) => x.gain > 0).slice(0, 3)
  return (
    <Card n={3} question={t('q3.buy')} hint={t('q3.hint')}>
      {better.length > 0 ? (
        <>
          <p className="soft">{t('better.buy')}</p>
          <ul className="better">
            {better.map(({ market: m, km, gain, landed }) => (
              <li key={m.id}>
                <a href={`#/market/${m.id}`}>{namesOf(m).main}</a>
                <b>{kilo(m.price)}</b>
                <p><span>{t('better.km', { n: km })}</span><strong>{t('better.save', { price: rupees(gain) })}</strong></p>
                <small>{t('buy.landed', { price: kilo(landed) })}</small>
              </li>
            ))}
          </ul>
        </>
      ) : <p>{t('buy.here')}</p>}
      {/* Buyers count kilos. */}
      {found.length > 0 && (
        <div className="trip">
          <Icon name="truck" />
          <TripNumber label={t('buy.need')} value={trip.bags} max={50000} unit={100} set={(bags) => setTrip({ ...trip, bags })} />
          <TripNumber label={t('better.cost')} value={trip.perKm} max={500} set={(perKm) => setTrip({ ...trip, perKm })} />
        </div>
      )}
    </Card>
  )
}
