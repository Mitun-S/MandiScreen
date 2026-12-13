import { useState } from 'react'
import { Badge } from './Cards'
import { Lines } from './Lines'
import { Meter } from './Meter'
import { kilo, type CaseId, type Example } from './data'
import { useWords } from './i18n'

const BUTTONS: Record<CaseId, [label: string, says: string]> = {
  real: ['Real prices', 'Nothing added. The gap between the lines keeps changing.'],
  ring1: ['Plant ring 1', 'Buyers copy the market but pay 5% less. The gap stops changing.'],
  ring2: ['Plant ring 2', 'Buyers hold one price. The market moves, theirs hardly does.'],
  resent: ['Re-send old prices', 'Nobody cheats. An office just sends each price three times.'],
}

type Call = [right: boolean, text: string]
/** What each method made of the prices, in words. */
const aiSays = (id: CaseId, flag: string): Call => {
  if (id === 'real') return flag === 'normal' ? [true, 'Not flagged'] : [false, 'Flagged by mistake']
  if (id === 'resent') return flag === 'repeat' ? [true, 'Old prices spotted'] : flag === 'look' ? [false, 'Mistaken for a ring'] : [false, 'Not noticed']
  return flag === 'look' ? [true, 'Ring spotted'] : flag === 'repeat' ? [true, 'Held price spotted'] : [false, 'Ring missed']
}
const oldSays = (id: CaseId, over: boolean): Call => {
  if (id === 'real') return over ? [false, 'Flagged by mistake'] : [true, 'Not flagged']
  if (id === 'resent') return over ? [false, 'Mistaken for a ring'] : [false, 'Not noticed']
  return over ? [true, 'Ring spotted'] : [false, 'Ring missed']
}

export function PlantRing({ example: x, limit }: { example: Example; limit: number }) {
  const { t, day } = useWords()
  const [id, setId] = useState<CaseId>('real')
  const now = x.cases[id]
  const shown = [...now.p, ...x.near, ...x.cases.real.p]
  const methods: [string, number, number, Call][] = [
    ['MandiScreen AI', now.quiet, limit, aiSays(id, now.flag)],
    ['Old method: price swings only', now.old, x.oldLimit, oldSays(id, now.old >= x.oldLimit)],
  ]
  return (
    <section className="panel plant" id="plant">
      <h2>Try it: plant a fake ring</h2>
      <div className="chips" role="group" aria-label="Choose prices">
        {(Object.keys(BUTTONS) as CaseId[]).map((k) => <button key={k} aria-pressed={id === k} onClick={() => setId(k)}>{BUTTONS[k][0]}</button>)}
      </div>
      <p className="says" aria-live="polite">{BUTTONS[id][1]}</p>
      <div className="plant-chart">
        <span className="top">{kilo(Math.max(...shown))}</span>
        <span className="bottom">{kilo(Math.min(...shown))}</span>
        <Lines price={now.p} near={x.near} before={x.cases.real.p} label={`${x.market}: 25 prices against nearby markets. ${BUTTONS[id][1]}`} />
        <span className="from">{day(x.d[0], false)}</span>
        <span className="to">{day(x.d[x.d.length - 1], false)}</span>
      </div>
      <p className="legend">
        <span><i className="key this" />{id === 'real' ? x.market : `${x.market}, changed by us`}</span>
        <span><i className="key near" />Nearby markets</span>
        {id !== 'real' && <span><i className="key before" />The real price</span>}
      </p>
      <div className="versus">
        {methods.map(([name, value, top, [right, text]]) => (
          <div key={name}>
            <p><b>{name}</b><Badge tone={right ? 'good' : 'bad'} icon={right ? 'normal' : 'look'}>{text}</Badge></p>
            <Meter value={value} limit={top} name={name} ends={[t('quiet.usual'), t('quiet.unusual')]} />
          </div>
        ))}
      </div>
    </section>
  )
}
