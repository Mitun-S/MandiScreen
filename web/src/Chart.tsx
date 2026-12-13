import { useEffect, useRef, useState } from 'react'
import { day, rupees, type Mandi, type Series } from './data'

const H = 280
const PAD = { top: 16, right: 12, bottom: 28, left: 52 }

function ticks(max: number) {
  const step = [250, 500, 1000, 2000, 2500, 5000].find((s) => max / s <= 5) ?? 10000
  return Array.from({ length: Math.floor(max / step) + 1 }, (_, i) => i * step)
}

export default function Chart({ mandi, series }: { mandi: Mandi; series: Series }) {
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(640)
  const [at, setAt] = useState<number | null>(null)

  useEffect(() => {
    const el = box.current
    if (!el) return
    const watch = new ResizeObserver(([entry]) => setWidth(Math.max(280, entry.contentRect.width)))
    watch.observe(el)
    return () => watch.disconnect()
  }, [])

  const time = series.d.map((d) => new Date(`${d}T00:00:00`).getTime())
  const first = time[0]
  const last = time[time.length - 1]
  const top = Math.max(...series.p, ...series.t.map((t) => t ?? 0)) * 1.06
  const x = (t: number) => PAD.left + ((t - first) / Math.max(1, last - first)) * (width - PAD.left - PAD.right)
  const y = (v: number) => H - PAD.bottom - (v / top) * (H - PAD.top - PAD.bottom)

  // Break a line where reports stop for over 3 weeks, so the chart never invents prices.
  const path = (values: (number | null)[]) => {
    let out = ''
    let prev = -1
    values.forEach((v, i) => {
      if (v == null) return
      const joined = prev >= 0 && time[i] - time[prev] < 21 * 864e5
      out += `${joined ? 'L' : 'M'}${x(time[i]).toFixed(1)} ${y(v).toFixed(1)}`
      prev = i
    })
    return out
  }

  const months: { t: number; label: string }[] = []
  const every = Math.max(1, Math.ceil((last - first) / (30 * 864e5) / Math.max(3, Math.floor(width / 90))))
  const cursor = new Date(first)
  cursor.setDate(1)
  cursor.setMonth(cursor.getMonth() + 1)
  for (let i = 0; cursor.getTime() <= last; i++, cursor.setMonth(cursor.getMonth() + 1)) {
    if (i % every === 0)
      months.push({
        t: cursor.getTime(),
        label: cursor.toLocaleDateString('en-IN', { month: 'short', year: '2-digit' }),
      })
  }

  const pick = (clientX: number) => {
    const left = box.current!.getBoundingClientRect().left
    const want = first + ((clientX - left - PAD.left) / (width - PAD.left - PAD.right)) * (last - first)
    let best = 0
    time.forEach((t, i) => {
      if (Math.abs(t - want) < Math.abs(time[best] - want)) best = i
    })
    setAt(best)
  }
  const key = (e: React.KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key]
    if (!step) return
    e.preventDefault()
    setAt((i) => Math.min(time.length - 1, Math.max(0, (i ?? time.length - 1) + step)))
  }

  const span = (b: { from: string; to: string }) => {
    const from = x(new Date(`${b.from}T00:00:00`).getTime())
    const to = x(new Date(`${b.to}T00:00:00`).getTime())
    return { x: from, width: Math.max(2, to - from), y: PAD.top, height: H - PAD.top - PAD.bottom }
  }
  const past = mandi.past ?? []

  return (
    <figure className="chart">
      <figcaption>
        <span><i className="key key-mandi" /> {mandi.name}</span>
        <span><i className="key key-typical" /> Typical Maharashtra price</span>
        {mandi.block && <span><i className="key key-block" /> The 25 reports we judged</span>}
        {past.length > 0 && <span><i className="key key-past" /> Earlier stretch that stood out</span>}
      </figcaption>
      <div
        ref={box}
        className="plot"
        tabIndex={0}
        role="img"
        aria-label={`Onion price at ${mandi.name} and the typical Maharashtra price, ${day(series.d[0])} to ${day(series.d[series.d.length - 1])}. Use the left and right arrow keys to read values.`}
        onPointerMove={(e) => pick(e.clientX)}
        onPointerDown={(e) => pick(e.clientX)}
        onPointerLeave={() => setAt(null)}
        onBlur={() => setAt(null)}
        onKeyDown={key}
      >
        <svg width={width} height={H} aria-hidden="true">
          {mandi.block && <rect className="block" {...span(mandi.block)} />}
          {past.map((b) => <rect key={b.from} className="past" {...span(b)} />)}
          {ticks(top).map((v) => (
            <g key={v}>
              <line className={v ? 'grid' : 'base'} x1={PAD.left} x2={width - PAD.right} y1={y(v)} y2={y(v)} />
              <text x={PAD.left - 8} y={y(v) + 4} textAnchor="end">{v.toLocaleString('en-IN')}</text>
            </g>
          ))}
          {months.map((m) => (
            <text key={m.t} x={x(m.t)} y={H - 8} textAnchor="middle">{m.label}</text>
          ))}
          <path className="line typical" d={path(series.t)} />
          <path className="line mandi" d={path(series.p)} />
          {at != null && (
            <g>
              <line className="cross" x1={x(time[at])} x2={x(time[at])} y1={PAD.top} y2={H - PAD.bottom} />
              {series.t[at] != null && <circle className="dot typical" cx={x(time[at])} cy={y(series.t[at]!)} r="5" />}
              <circle className="dot mandi" cx={x(time[at])} cy={y(series.p[at])} r="5" />
            </g>
          )}
        </svg>
        {at != null && (
          <div className="tip" style={x(time[at]) > width / 2 ? { right: width - x(time[at]) + 12 } : { left: x(time[at]) + 12 }}>
            <span>{day(series.d[at])}</span>
            <span><i className="key key-mandi" /> <b>{rupees(series.p[at])}</b> {mandi.name}</span>
            {series.t[at] != null && <span><i className="key key-typical" /> <b>{rupees(series.t[at]!)}</b> typical</span>}
          </div>
        )}
      </div>
      <p className="axis-note">Rupees per quintal (100 kg)</p>
    </figure>
  )
}
