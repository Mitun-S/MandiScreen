import { useEffect, useRef, useState } from 'react'
import { kilo, type Market, type Series, type Span } from './data'
import { useWords } from './i18n'

const PAD = { top: 12, right: 10, bottom: 26, left: 44 }
const DAY = 864e5
const when = (iso: string) => new Date(`${iso}T00:00:00`).getTime()

function ticks(max: number) {
  const step = [200, 500, 1000, 2000, 2500, 5000, 10000].find((s) => max / s <= 5) ?? 20000
  return Array.from({ length: Math.floor(max / step) + 1 }, (_, i) => i * step)
}

/** The picture itself, for a given size. Used on screen and on the printed slip. */
export function Plot({ market, series, width, height, at }: { market: Market; series: Series; width: number; height: number; at?: number | null }) {
  const { lang } = useWords()
  const time = series.d.map(when)
  const first = time[0]
  const last = time[time.length - 1]
  const top = Math.max(...series.p, ...series.n.map((v) => v ?? 0)) * 1.05
  const x = (t: number) => PAD.left + ((t - first) / Math.max(1, last - first)) * (width - PAD.left - PAD.right)
  const y = (v: number) => height - PAD.bottom - (v / top) * (height - PAD.top - PAD.bottom)

  // Break the line where reports stop for over 3 weeks, so the chart never invents prices.
  const line = (values: (number | null)[]) => {
    let out = ''
    let prev = -1
    values.forEach((v, i) => {
      if (v == null) return
      out += `${prev >= 0 && time[i] - time[prev] < 21 * DAY ? 'L' : 'M'}${x(time[i]).toFixed(1)} ${y(v).toFixed(1)}`
      prev = i
    })
    return out
  }
  const band = (s: Span, name: string) => <rect key={s.from} className={name} x={x(when(s.from))} y={PAD.top} width={Math.max(2, x(when(s.to)) - x(when(s.from)))} height={height - PAD.top - PAD.bottom} />

  const months: { t: number; label: string }[] = []
  const every = Math.max(1, Math.ceil((last - first) / (30 * DAY) / Math.max(3, Math.floor(width / 100))))
  const cursor = new Date(first)
  cursor.setDate(1)
  cursor.setMonth(cursor.getMonth() + 1)
  for (let i = 0; cursor.getTime() <= last; i++, cursor.setMonth(cursor.getMonth() + 1))
    if (i % every === 0) months.push({ t: cursor.getTime(), label: cursor.toLocaleDateString(`${lang}-IN-u-nu-latn`, { month: 'short', year: '2-digit' }) })

  return (
    <svg className="plot" width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
      {market.past?.map((s) => band(s, 'past'))}
      {market.block && band(market.block, 'judged')}
      {ticks(top).map((v) => (
        <g key={v}>
          <line className={v ? 'grid' : 'base'} x1={PAD.left} x2={width - PAD.right} y1={y(v)} y2={y(v)} />
          <text x={PAD.left - 8} y={y(v) + 4} textAnchor="end">{kilo(v)}</text>
        </g>
      ))}
      {months.map((m) => <text key={m.t} x={Math.min(x(m.t), width - 24)} y={height - 6} textAnchor="middle">{m.label}</text>)}
      <path className="line near" d={line(series.n)} />
      <path className="line this" d={line(series.p)} />
      {at != null && (
        <g>
          <line className="cross" x1={x(time[at])} x2={x(time[at])} y1={PAD.top} y2={height - PAD.bottom} />
          {series.n[at] != null && <circle className="dot near" cx={x(time[at])} cy={y(series.n[at])} r="5" />}
          <circle className="dot this" cx={x(time[at])} cy={y(series.p[at])} r="5" />
        </g>
      )}
    </svg>
  )
}

export function Legend({ market }: { market: Market }) {
  const { t } = useWords()
  return (
    <p className="legend">
      <span><i className="key this" />{t('chart.this')}</span>
      <span><i className="key near" />{t('chart.near')}</span>
      {market.block && <span><i className="key judged" />{t('chart.judged')}</span>}
      {!!market.past?.length && <span><i className="key past" />{t('chart.past')}</span>}
    </p>
  )
}

export function History({ market, series }: { market: Market; series: Series }) {
  const { t, day } = useWords()
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  const [at, setAt] = useState<number | null>(null)

  useEffect(() => {
    const watch = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    watch.observe(box.current!)
    return () => watch.disconnect()
  }, [])

  const time = series.d.map(when)
  const inside = width - PAD.left - PAD.right
  const pick = (clientX: number) => {
    const want = time[0] + ((clientX - box.current!.getBoundingClientRect().left - PAD.left) / inside) * (time[time.length - 1] - time[0])
    setAt(time.reduce((best, value, i) => (Math.abs(value - want) < Math.abs(time[best] - want) ? i : best), 0))
  }
  const key = (e: React.KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key]
    if (!step) return
    e.preventDefault()
    setAt((i) => Math.min(time.length - 1, Math.max(0, (i ?? time.length - 1) + step)))
  }
  const left = at == null ? 0 : PAD.left + ((time[at] - time[0]) / Math.max(1, time[time.length - 1] - time[0])) * inside

  return (
    <div
      ref={box}
      className="history"
      tabIndex={0}
      role="img"
      aria-label={`${t('chart.title')}: ${market.name}, ${day(series.d[0])} – ${day(series.d[series.d.length - 1])}`}
      onPointerMove={(e) => pick(e.clientX)}
      onPointerDown={(e) => pick(e.clientX)}
      onPointerLeave={() => setAt(null)}
      onBlur={() => setAt(null)}
      onKeyDown={key}
    >
      {width > 0 && <Plot market={market} series={series} width={width} height={240} at={at} />}
      {at != null && (
        <div className="tip" style={left > width / 2 ? { right: width - left + 12 } : { left: left + 12 }}>
          <span>{day(series.d[at])}</span>
          <span><i className="key this" /><b>{kilo(series.p[at])}</b> {t('chart.this')}</span>
          {series.n[at] != null && <span><i className="key near" /><b>{kilo(series.n[at])}</b> {t('chart.near')}</span>}
        </div>
      )}
    </div>
  )
}
