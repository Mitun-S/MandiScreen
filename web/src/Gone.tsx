import { kilo, nearestLive, spotOf, type LivePrice, type Market, type Stopped } from './data'
import { Icon } from './Icon'
import { useWords } from './i18n'
import { useNames, useWhere } from './sentences'

/** The nearest markets that still send prices, with how far they are. */
export function NearestList({ found }: { found: { market: Market; km: number }[] }) {
  const { t } = useWords()
  const names = useNames()
  const where = useWhere()
  return (
    <ul className="better nearest">
      {found.map(({ market: m, km }) => (
        <li key={m.id}>
          <a href={`#/market/${m.id}`}>{names(m).main}</a>
          <b>{kilo(m.price)}</b>
          <p><span>{where.full(m)}</span><span>{t('better.km', { n: km })}</span></p>
        </li>
      ))}
    </ul>
  )
}

/** A market without a verdict because its price history has ended: its last price, and where to look instead.
 *  Some of them are still in the government's list of today's prices (now); then that price is shown, and nobody is told it stopped. */
export function Gone({ market: m, all, now }: { market: Stopped; all: Market[]; now?: LivePrice | null }) {
  const { t, day } = useWords()
  const names = useNames()(m)
  const where = useWhere()
  const spot = spotOf(m)
  const today = now?.price != null && now.date && now.date > m.date ? { price: now.price, date: now.date } : null
  const found = spot ? nearestLive(spot, all, m.onion) : []
  return (
    <>
      <section className="market">
        <div>
          <h2>{names.main}{names.other && <span>{names.other}</span>}</h2>
          <p>{where.kind(m)} · {where.full(m)} · {t(`onion.${m.onion}`)}</p>
        </div>
      </section>
      <section className="panel gone">
        <p className="stale"><Icon name="weak" />{t(today ? 'gone.today' : 'gone.title')}</p>
        {today ? (
          <>
            <p>{t('gone.now', { price: t('price.kilo', { price: kilo(today.price) }), date: day(today.date) })}</p>
            <p className="soft">{t('gone.why', { date: day(m.date) })}</p>
          </>
        ) : (
          <p>{t('gone.last', { price: t('price.kilo', { price: kilo(m.price) }), date: day(m.date) })}</p>
        )}
        {found.length > 0 && (
          <>
            <h3>{t('gone.near')}</h3>
            <NearestList found={found} />
          </>
        )}
      </section>
    </>
  )
}
