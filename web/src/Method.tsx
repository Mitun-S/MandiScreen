import { useEffect, useState } from 'react'
import { day, load, type Snapshot, type Validation } from './data'

const pc = (n: number) => `${Math.round(n * 100)}%`
const K = '70'

const ABOUT: Record<string, string> = {
  raw_variation: 'The best-known cartel screen: flags prices that vary little.',
  steady_gap: 'Flags a mandi whose gap to other mandis barely moves.',
  either: 'Flags a steady gap, or prices that move less than elsewhere.',
  full: 'Adds a third question: is the price also lower than usual?',
}

export default function Method({ snap }: { snap: Snapshot }) {
  const [v, setV] = useState<Validation | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    load<Validation>('/data/validation.json').then(setV).catch(() => setFailed(true))
  }, [])
  if (!v) return <main><p className="plot-wait" role="status">{failed ? 'The test results could not be loaded. Reload the page.' : 'Loading test results'}</p></main>

  const usual = v.screens.find((s) => s.id === 'raw_variation')!
  const ours = v.screens.find((s) => s.id === 'full')!
  const halfway = snap.mandis.filter((m) => m.quality.midpointShare > 0.5)
  const renamed = snap.mandis.filter((m) => m.quality.sourceNames.length > 1)
  const example = renamed.find((m) => m.id === 'lasalgaon') ?? renamed[0]
  const rejected = Object.entries(snap.data.rejectedByReason)

  return (
    <main className="method">
      <section className="ask">
        <h1>We hid fake buyer rings in real prices, then went looking for them</h1>
        <p>
          When buyers agree on a price, two things tend to happen: the price sits low, and it stops moving freely. Nobody publishes a list of
          mandis with proven rings, so we planted our own in {v.blocks} real stretches of prices from {v.mandis} mandis{v.unseen && ' that we had not used while designing the screen'}, and counted how many each method found.
        </p>
      </section>

      <section className="panel">
        <h2>Share of planted rings found</h2>
        <p className="legend">
          <span><i className="swatch trend" /> Ring that follows the market</span>
          <span><i className="swatch fixed" /> Ring that fixes the price</span>
        </p>
        <div className="bars">
          {v.screens.map((s) => (
            <div key={s.id} className={s.id === 'full' ? 'row ours' : 'row'}>
              <div className="what"><b>{s.name}</b><span>{ABOUT[s.id]}</span></div>
              <div className="pair">
                {(['trend', 'fixed'] as const).map((kind) => {
                  const c = s[kind][K]
                  return (
                    <div key={kind} className="bar" tabIndex={0} title={`${pc(c.rate)} found. Likely range ${pc(c.low)} to ${pc(c.high)}.`}>
                      <i className={kind} style={{ width: `${c.rate * 82}%` }} /><span>{pc(c.rate)}</span>
                    </div>
                  )
                })}
              </div>
            </div>
          ))}
        </div>
        <p className="limits">
          In each planted ring, price movement is cut by {K}% and the price is {pc(v.priceDrop)} lower. Every method uses a cut-off that 5% of all real stretches pass. On the mandis tested here, ours flagged {pc(ours.real.rate)} of real stretches.
        </p>
      </section>

      <section className="prose">
        <h2>What the numbers say</h2>
        <p>
          The best-known screen found {pc(usual.trend[K].rate)} of rings that follow the market. Ours found {pc(ours.trend[K].rate)}. For rings that fix the price, the best-known
          screen found {pc(usual.fixed[K].rate)} and ours {pc(ours.fixed[K].rate)}.
        </p>
        <p className="callout">{v.note}</p>

        <h2>What it misses</h2>
        <ul>
          <li>Weak rings. When movement is cut by only half, we find {pc(ours.trend['50'].rate)} of rings that follow the market and {pc(ours.fixed['50'].rate)} of rings that fix the price.</li>
          <li>Rings that cover the whole state. We compare mandis with each other, so if all of them were low together, none would stand out.</li>
          <li>Rings that never stop. Each mandi is compared with its own past, so one that has always been controlled looks normal.</li>
          <li>Honest but lazy reporting. When a mandi repeats the same price for three reports, we wrongly flag it {pc(ours.lazy.rate)} of the time.</li>
        </ul>

        <h2>Where the data is weak</h2>
        <ul>
          {example && (
            <li>
              Mandis keep changing names in the official data. {example.name} appears as {example.quality.sourceNames.map((n) => `"${n.trim()}"`).join(', ')}. We joined {snap.data.rawNames} names into {snap.data.mandis} mandis.
            </li>
          )}
          {halfway.length > 0 && (
            <li>
              Some "most common" prices are not real prices. At {halfway.slice(0, 3).map((m) => `${m.name} (${pc(m.quality.midpointShare)} of days)`).join(', ')}, the figure is
              just halfway between the lowest and highest price. We show these prices but do not judge them.
            </li>
          )}
          <li>
            We threw out {snap.data.rejectedRows.toLocaleString('en-IN')} of {snap.data.rawRows.toLocaleString('en-IN')} rows as impossible
            {rejected.length > 0 && <>: {rejected.map(([why, n]) => `${why} (${n})`).join(', ')}</>}.
          </li>
          <li>The feed has no figures for how many onions arrived, so a shortage or glut can look like odd behaviour.</li>
        </ul>

        <h2>All results</h2>
        <div className="table">
          <table>
            <thead>
              <tr><th>Method</th><th className="num">Follows market, 50%</th><th className="num">70%</th><th className="num">90%</th><th className="num">Fixes price, 50%</th><th className="num">70%</th><th className="num">90%</th><th className="num">Lazy reporting wrongly flagged</th><th className="num">Real prices flagged</th></tr>
            </thead>
            <tbody>
              {v.screens.map((s) => (
                <tr key={s.id}>
                  <td>{s.name}</td>
                  {[s.trend['50'], s.trend['70'], s.trend['90'], s.fixed['50'], s.fixed['70'], s.fixed['90'], s.lazy, s.real].map((c, i) => (
                    <td key={i} className="num">{pc(c.rate)}<small>{pc(c.low)} to {pc(c.high)}</small></td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="limits">The smaller figures are the range we would expect 95% of the time if we had picked a different set of mandis.</p>

        <h2>How a mandi is judged</h2>
        <ol>
          <li>Each day, we take the middle price of all other mandis. That is the "typical Maharashtra price".</li>
          <li>We take the mandi's newest {v.reportsPerBlock} price reports and ask three questions. Is its gap to the typical price unusually steady? Do its prices move less than usual, next to other mandis? Is it lower than usual?</li>
          <li>We compare the answers with the same mandi's earlier reports, so every mandi is judged against itself.</li>
          <li>If the result is more unusual than 95% of all stretches we measured, it is "worth a closer look".</li>
        </ol>
        <p>
          The idea comes from <a href="https://www.ftc.gov/reports/variance-screen-collusion">a US Federal Trade Commission paper</a>: when a ring of fish sellers collapsed, prices fell 16% and began
          to swing far more. Economists have also found <a href="https://ideas.repec.org/a/oup/ajagec/v86y2004i1p236-253.html">buyer collusion in North Indian wheat mandis</a>, using detailed auction records.
          Data covers {day(snap.data.firstDate)} to {day(snap.data.lastDate)}.
        </p>
      </section>
    </main>
  )
}
