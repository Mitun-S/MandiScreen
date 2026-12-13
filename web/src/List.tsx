import { useState } from 'react'
import { Badge } from './Badge'
import { day, FLAG_TEXT, rupees, type Flag, type Mandi, type Snapshot } from './data'

type Key = 'name' | 'price' | 'gapPct' | 'flag' | 'days'
const RANK: Record<Flag, number> = { look: 0, normal: 1, weak: 2 }
const value = (m: Mandi, k: Key) => (k === 'flag' ? RANK[m.flag] * 100 - (m.score ?? 0) : k === 'days' ? m.quality.days : m[k])

export default function List({ snap }: { snap: Snapshot }) {
  const [by, setBy] = useState<{ key: Key; up: boolean }>({ key: 'flag', up: true })
  const [only, setOnly] = useState<Flag | 'all'>('all')
  const count = (f: Flag) => snap.mandis.filter((m) => m.flag === f).length

  const rows = snap.mandis
    .filter((m) => only === 'all' || m.flag === only)
    .sort((a, b) => {
      const x = value(a, by.key)
      const y = value(b, by.key)
      if (x == null || y == null) return x == null ? 1 : -1
      return (typeof x === 'string' ? x.localeCompare(y as string) : x - (y as number)) * (by.up ? 1 : -1)
    })

  const head = (key: Key, label: string, cls = '') => (
    <th className={cls} aria-sort={by.key === key ? (by.up ? 'ascending' : 'descending') : 'none'}>
      <button onClick={() => setBy({ key, up: by.key === key ? !by.up : true })}>
        {label}<i aria-hidden="true">{by.key === key ? (by.up ? '▲' : '▼') : ''}</i>
      </button>
    </th>
  )

  return (
    <main>
      <section className="ask">
        <h1>All {snap.mandis.length} mandis</h1>
        <p>Onion prices in {snap.state}, up to {day(snap.asOf)}. The ones worth a closer look come first.</p>
        <div className="filters" role="group" aria-label="Show">
          <button aria-pressed={only === 'all'} onClick={() => setOnly('all')}>All {snap.mandis.length}</button>
          {(['look', 'normal', 'weak'] as Flag[]).map((f) => (
            <button key={f} aria-pressed={only === f} onClick={() => setOnly(f)}>{FLAG_TEXT[f]} {count(f)}</button>
          ))}
        </div>
      </section>
      <div className="table">
        <table>
          <thead>
            <tr>
              {head('name', 'Mandi')}
              {head('price', 'Latest price', 'num')}
              {head('gapPct', 'Against typical', 'num extra')}
              {head('flag', 'Result')}
              {head('days', 'Days of data', 'num extra')}
            </tr>
          </thead>
          <tbody>
            {rows.map((m) => (
              <tr key={m.id}>
                <td><a href={`#/mandi/${m.id}`}>{m.name}</a><small>{m.district}{m.past && m.past.length > 0 && `, stood out ${m.past.length === 1 ? 'once' : `${m.past.length} times`} earlier`}</small></td>
                <td className="num">
                  {rupees(m.price)}
                  <small>{day(m.date, false)}</small>
                </td>
                <td className="num extra">{m.gapPct == null ? 'No data' : `${m.gapPct > 0 ? '+' : ''}${Math.round(m.gapPct)}%`}</td>
                <td><Badge flag={m.flag} /></td>
                <td className="num extra">{m.quality.days}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!rows.length && <p className="none">No mandi has this result right now.</p>}
      </div>
      <p className="limits">A flag means the price pattern is unusual for that mandi. It is a reason to ask questions, not a finding against anyone.</p>
    </main>
  )
}
