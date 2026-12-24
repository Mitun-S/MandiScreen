import { useState } from 'react'
import { Badge } from './Cards'
import { Lines } from './Lines'
import { Meter } from './Meter'
import { kilo, type CaseId, type Example } from './data'
import { useWords, type Key } from './i18n'

const CASES: CaseId[] = ['real', 'ring1', 'ring2', 'resent']

type Call = [right: boolean, text: Key]
/** What each method made of the prices, in words. */
const aiSays = (id: CaseId, flag: string): Call => {
  if (id === 'real') return flag === 'normal' ? [true, 'call.ok'] : [false, 'call.wrong']
  if (id === 'resent') return flag === 'repeat' ? [true, 'call.old'] : flag === 'look' ? [false, 'call.mistaken'] : [false, 'call.none']
  return flag === 'look' ? [true, 'call.ring'] : flag === 'repeat' ? [true, 'call.held'] : [false, 'call.missed']
}
const oldSays = (id: CaseId, over: boolean): Call => {
  if (id === 'real') return over ? [false, 'call.wrong'] : [true, 'call.ok']
  if (id === 'resent') return over ? [false, 'call.mistaken'] : [false, 'call.none']
  return over ? [true, 'call.ring'] : [false, 'call.missed']
}

export function PlantRing({ example: x, limit }: { example: Example; limit: number }) {
  const { t, day } = useWords()
  const [id, setId] = useState<CaseId>('real')
  const now = x.cases[id]
  const shown = [...now.p, ...x.near, ...x.cases.real.p]
  const methods: [string, number, number, Call][] = [
    [t('h.ai'), now.quiet, limit, aiSays(id, now.flag)],
    [`${t('h.old')}: ${t('h.old.about')}`, now.old, x.oldLimit, oldSays(id, now.old >= x.oldLimit)],
  ]
  return (
    <section className="panel plant" id="plant">
      <h2>{t('plant.title')}</h2>
      <div className="chips" role="group" aria-label={t('plant.title')}>
        {CASES.map((k) => <button key={k} aria-pressed={id === k} onClick={() => setId(k)}>{t(`plant.${k}`)}</button>)}
      </div>
      <p className="says" aria-live="polite">{t(`plant.${id}.says`)}</p>
      <div className="plant-chart">
        <span className="top">{kilo(Math.max(...shown))}</span>
        <span className="bottom">{kilo(Math.min(...shown))}</span>
        <Lines price={now.p} near={x.near} before={x.cases.real.p} label={`${x.market}: ${t('chart.this')}, ${t('chart.near')}. ${t(`plant.${id}.says`)}`} />
        <span className="from">{day(x.d[0], false)}</span>
        <span className="to">{day(x.d[x.d.length - 1], false)}</span>
      </div>
      <p className="legend">
        <span><i className="key this" />{id === 'real' ? x.market : t('plant.changed', { market: x.market })}</span>
        <span><i className="key near" />{t('chart.near')}</span>
        {id !== 'real' && <span><i className="key before" />{t('plant.before')}</span>}
      </p>
      <div className="versus">
        {methods.map(([name, value, top, [right, text]]) => (
          <div key={name}>
            <p><b>{name}</b><Badge tone={right ? 'good' : 'bad'} icon={right ? 'normal' : 'look'}>{t(text)}</Badge></p>
            <Meter value={value} limit={top} name={name} ends={[t('quiet.usual'), t('quiet.unusual')]} />
          </div>
        ))}
      </div>
    </section>
  )
}
