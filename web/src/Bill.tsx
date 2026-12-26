import { useState } from 'react'
import { createPortal, flushSync } from 'react-dom'
import { checkBill, CUTS, NO_CUTS, notYours, wrongSum, type Bill as BillNumbers, type Checked, type Line, type Rules } from './billsum'
import law from './charges.json'
import { cropOf, kilo, rupees, type Market } from './data'
import { HELPLINE } from './help'
import { useWords, type Key } from './i18n'
import { Icon } from './Icon'
import { useNames } from './sentences'
import { TripNumber } from './TakeHome'

type Source = { title?: string; url?: string; in?: string; section?: string; page?: number }
type State = { source?: string; changedTo?: number; payNow?: string; disputes?: string; desk?: { phone: string }; wholesale?: unknown; farmers?: unknown }
const SOURCES = law.sources as Record<string, Source>
const MAIN = CUTS.slice(0, 4)
const MORE = CUTS.slice(4)

/** The address and name of a rule; a section takes both from its Act when it has none of its own. */
function sourceOf(id: string) {
  const s = SOURCES[id]
  const act = s.in ? SOURCES[s.in] : s
  const url = s.url ?? act.url!
  return { title: act.title!, section: s.section, url: s.page ? `${url}#page=${s.page}` : url }
}

/** "Check my bill": the sum, and which cuts the state's market law does not put on the seller. Everything stays on the phone. */
export function Bill({ market: m }: { market: Market }) {
  const { t, day, lang } = useWords()
  const names = useNames()(m)
  const [bill, setBill] = useState<BillNumbers>({ weight: 0, price: 0, brought: 0, paid: 0, cuts: NO_CUTS })
  /** the day of printing, while the letter prints */
  const [printing, setPrinting] = useState<string | null>(null)
  const state = (law.states as Record<string, State | undefined>)[m.state] ?? {}
  const rules = (state[m.kind] ?? {}) as Rules
  // The texts the rules of this kind of market really come from, not only the state's Act.
  const texts = [...new Set(Object.values(rules).flatMap(([, id]) => (id ? [sourceOf(id).title] : [])))]
  const basis = texts.length > 0 && t('bill.basis', { law: texts.join('; '), date: day(law.checked) })
  const act = state.source && texts.includes(SOURCES[state.source].title!)
  const got = checkBill(bill, rules)
  const wrong = wrongSum(got?.missing ?? null)
  const crop = cropOf(m.id)
  const word = lang === 'en' ? t(`crop.${crop}` as Key).toLowerCase() : t(`crop.${crop}` as Key)
  const name = (l: Line) => (l.kg ? t('bill.weightcut', { kg: l.kg.toLocaleString('en-IN') }) : t(`bill.${l.cut}`))
  const field = (key: 'weight' | 'price' | 'brought' | 'paid', max: number) => <TripNumber decimals label={t(`bill.in.${key}`)} value={bill[key]} max={max} set={(n) => setBill({ ...bill, [key]: n })} />
  const cuts = (list: readonly (typeof CUTS)[number][]) => list.map((c) => <TripNumber key={c} decimals label={t(`bill.${c}`)} value={bill.cuts[c]} max={10000000} set={(n) => setBill({ ...bill, cuts: { ...bill.cuts, [c]: n } })} />)
  const letter = got && (got.back > 0 || got.ask > 0 || wrong > 0) ? letterOf(got) : null

  /** The complaint in plain lines: the same words for the printed slip and for WhatsApp. */
  function letterOf(c: Checked) {
    const back = c.lines.filter((l) => notYours(l.status))
    const ask = c.lines.filter((l) => !notYours(l.status) && l.status !== 'own')
    const row = (l: Line) => `${name(l)}: ${rupees(l.amount)}`
    const rule = (l: Line) => {
      const s = l.source && sourceOf(l.source)
      return s ? `${row(l)} (${s.title}${s.section ? `, ${t('bill.section', { n: s.section })}` : ''})` : row(l)
    }
    return {
      to: t(m.kind === 'farmers' ? 'bill.to.officer' : 'bill.to.market', { market: names.main }),
      start: t('bill.letter.start', { crop: word, market: names.main }),
      sum: `${sum(c)} ${t('bill.letter.due', { cuts: rupees(c.gross - c.due), price: `${c.due < 0 ? '-' : ''}${rupees(Math.abs(c.due))}` })}`,
      parts: [
        back.length > 0 && { says: t('bill.letter.back', { price: rupees(c.back) }), rows: back.map(rule) },
        wrong > 0 && { says: t('bill.letter.short', { price: rupees(c.missing!) }), rows: [] },
        ask.length > 0 && { says: t('bill.letter.ask'), rows: ask.map(row) },
      ].filter((p) => p !== false),
    }
  }
  function sum(c: Checked) {
    return t('bill.gross', { kg: bill.weight.toLocaleString('en-IN'), price: kilo(bill.price), total: rupees(c.gross) })
  }
  function left(c: Checked) {
    return c.due > 0 ? t('bill.due', { price: rupees(c.due) }) : c.due < 0 ? t('bill.lose', { price: rupees(-c.due) }) : t('bill.nothing')
  }
  const message = letter && [letter.to, letter.start, letter.sum, ...letter.parts.flatMap((p) => [p.says, ...p.rows.map((r) => `- ${r}`)]), t('bill.letter.attach'), t('bill.letter.thanks')].join('\n')

  const print = () => {
    // Only this slip may print, not the price slip as well: index.css hides that one while the page carries the mark.
    flushSync(() => setPrinting(new Date().toLocaleDateString('en-CA')))
    document.body.classList.add('print-bill')
    addEventListener('afterprint', () => {
      document.body.classList.remove('print-bill')
      setPrinting(null)
    }, { once: true })
    window.print()
  }

  return (
    <>
      <div className="trip extras">{field('weight', 1000000)}{field('price', 100000)}</div>
      <b>{t('bill.off')}</b>
      <div className="trip extras">{cuts(MAIN)}</div>
      <details>
        <summary>{t('bill.more')}</summary>
        <div className="trip extras">{cuts(MORE)}{field('brought', 1000000)}</div>
      </details>
      <div className="trip extras">{field('paid', 100000000)}</div>

      <div className="bill-says" aria-live="polite">
        {!got ? <p>{t('bill.empty')}</p> : (
          <>
            <p>{sum(got)}</p>
            <p className="bill-due">{left(got)}</p>
            {got.back > 0 && <p className="take-best loss"><Icon name="look" /><span>{t('bill.back', { price: rupees(got.back) })}</span></p>}
            {wrong > 0 && <p className="take-best loss"><Icon name="look" /><span>{t('bill.short', { price: rupees(got.missing!) })}</span></p>}
            {wrong < 0 && <p><b>{t('bill.over', { price: rupees(-got.missing!) })}</b></p>}
            {got.missing != null && wrong === 0 && <p className="take-best"><Icon name="normal" /><span>{t('bill.right')}</span></p>}
          </>
        )}
      </div>
      {got && got.lines.length > 0 && (
        <ul className="better bill-lines">
          {got.lines.map((l) => {
            const s = l.source && sourceOf(l.source)
            return (
              <li key={`${l.cut}${l.kg ?? ''}`}>
                <span>{name(l)}</span>
                <b className={notYours(l.status) ? 'loss' : undefined}>{rupees(l.amount)}</b>
                <p>
                  <span>{l.cut === 'commission' && `${t('bill.share', { n: ((100 * l.amount) / got.gross).toFixed(1) })} `}{t(`bill.is.${l.status}`)}</span>
                  {s && <a href={s.url} target="_blank" rel="noreferrer">{s.section ? t('bill.section', { n: s.section }) : t('bill.source')}</a>}
                </p>
              </li>
            )
          })}
        </ul>
      )}
      {letter && (
        <div className="next">
          <b>{t('bill.slip')}</b>
          <p>{letter.to}. {t('bill.slip.says')}</p>
          {state.disputes && m.kind === 'wholesale' && <p>{t('bill.decides')} <a href={sourceOf(state.disputes).url} target="_blank" rel="noreferrer">{t('bill.section', { n: sourceOf(state.disputes).section! })}</a></p>}
          <div className="buttons">
            <a className="button main" target="_blank" rel="noreferrer" href={`https://wa.me/?text=${encodeURIComponent(message!)}`}><Icon name="share" />{t('bill.send')}</a>
            <button className="button" onClick={print}><Icon name="print" />{t('bill.print')}</button>
          </div>
          <p>
            <a href={HELPLINE.dial}>{t('act.call', { phone: HELPLINE.phone })}</a>
            {state.desk && <> · <a href={`tel:${state.desk.phone.replace(/^0/, '+91').replace(/-/g, '')}`}>{t('bill.desk', { phone: state.desk.phone })}</a></>}
          </p>
        </div>
      )}
      {state.payNow && <p className="soft">{t('bill.pay')} <a href={sourceOf(state.payNow).url} target="_blank" rel="noreferrer">{t('bill.section', { n: sourceOf(state.payNow).section! })}</a></p>}
      {m.state === 'AP' && <p className="soft">{t('bill.note.AP')}</p>}
      <p className="soft">
        {basis || t('bill.nolaw')} {act && state.changedTo && `${t('bill.upto', { year: state.changedTo })} `}{t('bill.note')}
      </p>

      {printing && letter && createPortal(
        <article className="slip bill-slip">
          <header><b>MandiScreen</b><span>{t('bill.letter.title')}</span><span>{day(printing)}</span></header>
          <h1>{letter.to}</h1>
          <p>{letter.start}</p>
          <p>{letter.sum}</p>
          {letter.parts.map((p) => <div key={p.says}><p><b>{p.says}</b></p>{p.rows.length > 0 && <ul>{p.rows.map((r) => <li key={r}>{r}</li>)}</ul>}</div>)}
          <p>{t('bill.letter.attach')}</p>
          <p>{t('bill.letter.thanks')}</p>
          <p className="sign">{t('bill.letter.sign')}</p>
          <footer>{basis} {t('foot.notgov')}. {t('act.call', { phone: HELPLINE.phone })}.</footer>
        </article>,
        document.body,
      )}
    </>
  )
}
