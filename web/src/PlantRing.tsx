import { useEffect, useRef, useState } from 'react'
import { Meter } from './Meter'
import { day, load } from './data'

type Case = { p: number[]; full: number; raw: number }
type Example = { mandi: string; d: string[]; typical: number[]; limit: { full: number; raw: number }; cases: Record<'real' | 'trend' | 'fixed', Case> }

const BUTTONS = [
  ['real', 'Real prices'],
  ['trend', 'Plant ring 1'],
  ['fixed', 'Plant ring 2'],
] as const
const SAYS = {
  real: ['Real prices at Lasalgaon.', 'The gap between the lines keeps changing.'],
  trend: ['Fake ring 1: buyers copy the market, but pay 5% less.', 'The gap stops changing.'],
  fixed: ['Fake ring 2: buyers hold one price.', 'The market falls, but theirs hardly moves.'],
}
const H = 250

export function PlantRing() {
  const [x, setX] = useState<Example | null>(null)
  const [on, setOn] = useState<'real' | 'trend' | 'fixed'>('real')
  const box = useRef<HTMLDivElement>(null)
  const [w, setW] = useState(0)
  useEffect(() => {
    load<Example>('/data/example.json').then(setX).catch(() => {})
  }, [])
  useEffect(() => {
    if (!box.current) return
    const watch = new ResizeObserver(([e]) => setW(e.contentRect.width))
    watch.observe(box.current)
    return () => watch.disconnect()
  }, [x])
  if (!x) return null

  const px = (i: number) => 46 + (i / (x.d.length - 1)) * (w - 58)
  const py = (v: number) => 12 + (1 - (v - 1500) / 3500) * (H - 40)
  const line = (v: number[]) => v.map((p, i) => `${i ? 'L' : 'M'}${px(i).toFixed(1)} ${py(p).toFixed(1)}`).join('')
  const now = x.cases[on]
  const verdict = (hit: boolean) =>
    on === 'real' ? (hit ? 'Flagged' : 'Not flagged, correct') : hit ? 'Ring spotted' : 'Ring missed'

  return (
    <section className="panel plant">
      <h2>Try it: plant a fake ring</h2>
      <div className="filters" role="group" aria-label="Choose prices">
        {BUTTONS.map(([k, label]) => <button key={k} aria-pressed={on === k} onClick={() => setOn(k)}>{label}</button>)}
      </div>
      <p className="says" aria-live="polite"><b>{SAYS[on][0]}</b> {SAYS[on][1]}</p>
      <div ref={box} style={{ minHeight: H }}>
        {w > 0 && <svg width={w} height={H} role="img" aria-label={`${SAYS[on].join(' ')} Chart of 25 prices.`}>
          {[2000, 3000, 4000].map((v) => (
            <g key={v}><line className="grid" x1="46" x2={w - 12} y1={py(v)} y2={py(v)} /><text x="40" y={py(v) + 4} textAnchor="end">{v.toLocaleString('en-IN')}</text></g>
          ))}
          <text x="46" y={H - 4}>{day(x.d[0], false)}</text>
          <text x={w - 12} y={H - 4} textAnchor="end">{day(x.d[x.d.length - 1], false)}</text>
          {on !== 'real' && <path className="line ghost" d={line(x.cases.real.p)} />}
          <path className="line typical" d={line(x.typical)} />
          <path className="line mandi" style={{ d: `path("${line(now.p)}")` } as React.CSSProperties} d={line(now.p)} />
        </svg>}
      </div>
      <p className="legend">
        <span><i className="key key-mandi" /> {on === 'real' ? 'Lasalgaon, real' : 'With the fake ring'}</span>
        <span><i className="key key-typical" /> Market price</span>
        {on !== 'real' && <span><i className="key key-ghost" /> Real price before</span>}
      </p>
      <div className="versus">
        {([['MandiScreen', now.full, x.limit.full], ['Old method: price swings only', now.raw, x.limit.raw]] as const).map(([name, score, limit]) => {
          const hit = score > limit
          const good = on === 'real' ? !hit : hit
          return (
            <div key={name}>
              <p><b>{name}</b> <span className={`badge ${good ? 'normal' : 'look'}`}>{verdict(hit)}</span></p>
              <Meter score={score} limit={limit} label={name} />
            </div>
          )
        })}
      </div>
      <p className="limits">Real Lasalgaon prices, 14 Nov to 12 Dec 2026. Only the rings are fake.</p>
    </section>
  )
}
