import { useEffect, useState } from 'react'
import { PlantRing } from './PlantRing'
import { load, type Snapshot, type Validation } from './data'

const pc = (n: number) => `${Math.round(n * 100)}%`

export default function Method({ snap }: { snap: Snapshot }) {
  const [v, setV] = useState<Validation | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    load<Validation>('/data/validation.json').then(setV).catch(() => setFailed(true))
  }, [])
  if (!v) return <main><p className="plot-wait" role="status">{failed ? 'The results could not be loaded. Reload the page.' : 'Loading'}</p></main>

  const old = v.screens.find((s) => s.id === 'raw_variation')!
  const ours = v.screens.find((s) => s.id === 'full')!
  const rows = snap.data.rawRows.toLocaleString('en-IN')
  const halfway = snap.mandis.filter((m) => m.quality.midpointShare > 0.5).length
  const steps = [
    ['Collect', `${rows} real onion prices`, 'from data.gov.in'],
    ['Clean', `${snap.data.rawNames} spellings`, `joined into ${snap.data.mandis} mandis`],
    ['Compare', 'Each mandi', 'against all the others, every day'],
    ['Judge', 'Too steady? Too still? Too low?', 'against its own past'],
    ['Explain', 'Normal, look closer,', 'or data too weak'],
  ]

  return (
    <main className="method">
      <section className="ask">
        <h1>When buyers secretly agree, a price goes quiet</h1>
        <p>A group of buyers who fix a price is called a <b>ring</b>. Their price sits low and stops moving freely. MandiScreen looks for that.</p>
      </section>

      <PlantRing />

      <section>
        <h2>How it works</h2>
        <ol className="flow">
          {steps.map(([name, a, b]) => <li key={name}><b>{name}</b><span>{a}</span><span>{b}</span></li>)}
        </ol>
      </section>

      <section className="panel">
        <h2>We did this {v.blocks} times, on {v.mandis} new mandis</h2>
        <p className="legend">
          <span><i className="swatch trend" /> Ring 1: copies the market</span>
          <span><i className="swatch fixed" /> Ring 2: holds one price</span>
        </p>
        <div className="bars">
          {([['Old method', 'Looks at price swings only', old], ['MandiScreen', 'Asks all three questions', ours]] as const).map(([name, about, s]) => (
            <div key={name} className={s === ours ? 'row ours' : 'row'}>
              <div className="what"><b>{name}</b><span>{about}</span></div>
              <div className="pair">
                {(['trend', 'fixed'] as const).map((k) => (
                  <div key={k} className="bar"><i className={k} style={{ width: `${s[k]['70'].rate * 82}%` }} /><span>{pc(s[k]['70'].rate)} spotted</span></div>
                ))}
              </div>
            </div>
          ))}
        </div>
        <p className="callout">{v.note}</p>
      </section>

      <section className="prose">
        <h2>What it can't do</h2>
        <ul>
          <li><b>Prove anything.</b> A flag means "look here first".</li>
          <li><b>Catch weak rings well.</b> It spots {pc(ours.trend['50'].rate)} to {pc(ours.fixed['50'].rate)} of them.</li>
          <li><b>Catch a statewide or never-ending ring.</b> There is nothing normal to compare it with.</li>
          <li><b>Ignore lazy reporting.</b> It wrongly flags {pc(ours.lazy.rate)} of mandis that re-send old prices.</li>
        </ul>

        <details>
          <summary>All test results</summary>
          <div className="table">
            <table>
              <thead><tr><th>Method</th><th className="num">Ring 1, weak</th><th className="num">medium</th><th className="num">strong</th><th className="num">Ring 2, weak</th><th className="num">medium</th><th className="num">strong</th><th className="num">Lazy reporting, wrongly flagged</th><th className="num">Real prices flagged</th></tr></thead>
              <tbody>
                {v.screens.map((s) => (
                  <tr key={s.id}>
                    <td>{s.name}</td>
                    {[s.trend['50'], s.trend['70'], s.trend['90'], s.fixed['50'], s.fixed['70'], s.fixed['90'], s.lazy, s.real].map((c, i) => <td key={i} className="num">{pc(c.rate)}<small>{pc(c.low)} to {pc(c.high)}</small></td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="limits">Weak, medium and strong rings cut price movement by 50%, 70% and 90%. All lower the price by 5%. Small figures show the 95% range. Each method's limit is set so that 5% of real price stretches pass it.</p>
        </details>
        <details>
          <summary>Problems we fixed in the data</summary>
          <ul>
            <li>One mandi has many names: "Yeola", "Yeola APMC", "APMC Yeola".</li>
            <li>{halfway} mandis report a made-up "most common" price: the halfway point between lowest and highest. We show it but don't judge it.</li>
            <li>{snap.data.rejectedRows} of {rows} prices was impossible, so we removed it.</li>
            <li>The feed doesn't say how many onions arrived.</li>
          </ul>
        </details>
        <details>
          <summary>Research behind it</summary>
          <ul>
            <li><a href="https://www.ftc.gov/reports/variance-screen-collusion">US Federal Trade Commission paper</a>: when a ring of fish sellers broke up, prices fell 16% and began to swing far more.</li>
            <li><a href="https://ideas.repec.org/a/oup/ajagec/v86y2004i1p236-253.html">Banerji and Meenakshi, 2004</a>: found buyer rings in North Indian wheat mandis.</li>
          </ul>
        </details>
      </section>
    </main>
  )
}
