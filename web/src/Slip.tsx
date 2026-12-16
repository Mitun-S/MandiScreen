import { createPortal } from 'react-dom'
import { FlagBadge, VerdictBadge } from './Cards'
import { Legend, Plot } from './History'
import { kilo, rupees, type Market, type Role, type Series } from './data'
import { HELPLINE } from './help'
import { useWords, type Key } from './i18n'
import { questionKey, rainKey, useGapText, usePatternText, useReasons, useWhere } from './sentences'

/** A one-page evidence sheet. Hidden on screen, and the only thing that prints. */
export function Slip({ market: m, asOf, role, series }: { market: Market; asOf: string; role: Role; series: Series | null }) {
  const { t, day } = useWords()
  const gap = useGapText()(m)
  const reasons = useReasons()(m)
  const pattern = usePatternText()(m)
  const where = useWhere()
  return createPortal(
    <article className="slip">
      <header><b>MandiScreen</b><span>{m.onion === 'big' || m.onion === 'small' ? t('slip.title') : t('slip.title.crop', { crop: t(`crop.${m.onion}` as Key) })}</span><span>{day(asOf)}</span></header>
      <h1>{m.name}{m.local && `, ${m.local}`}</h1>
      <p>{where.kind(m)} · {where.full(m)} · {t(`onion.${m.onion}`)}</p>
      <table>
        <tbody>
          <tr><th>{t('price.date', { date: day(m.date) })}</th><td>{t('price.kilo', { price: kilo(m.price) })} ({t('price.quintal', { price: rupees(m.price) })})</td></tr>
          {m.near != null && <tr><th>{t('price.near', { price: kilo(m.near) })}</th><td>{gap}</td></tr>}
          <tr><th>{t(role === 'sell' ? 'q1.sell' : 'q1.buy')}</th><td><VerdictBadge market={m} role={role} /></td></tr>
          <tr><th>{t(questionKey(m))}</th><td><FlagBadge flag={m.flag} kind={m.kind} /> {pattern}</td></tr>
          {m.rain14 != null && <tr><th>{t('check.title')}</th><td>{t(rainKey(m.rain14), { n: Math.round(m.rain14) })}</td></tr>}
        </tbody>
      </table>
      <p>{reasons.join(' ')}</p>
      {series && <><Legend market={m} /><Plot market={m} series={series} width={680} height={260} /></>}
      <p><b>{t('why.notproof')}</b> {t(m.kind === 'farmers' ? 'act.ask.board' : 'act.ask')}</p>
      <footer>{t('foot.source')}. {t('foot.notgov')}. {t('act.call', { phone: HELPLINE.phone })}. {location.origin}/#/market/{m.id}</footer>
    </article>,
    document.body,
  )
}
