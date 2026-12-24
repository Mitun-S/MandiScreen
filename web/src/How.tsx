import { useEffect, useState } from 'react'
import { FlagBadge } from './Cards'
import { Lines } from './Lines'
import { Meter } from './Meter'
import { PlantRing } from './PlantRing'
import { load, type Example, type Index, type Market, type Rate, type Rings, type Validation } from './data'
import { LANGUAGES, useWords, type Key } from './i18n'

const pc = (r: Rate) => `${Math.round(r.v * 100)}%`

/** One crop's model, tested on locked 2025-2026 prices (from data/model/multicrop_eval_report.json). */
type CropAi = {
  trained: string
  tested: string
  blocks: number
  trainBlocks: number
  markets: number
  ringsFound: Rate
  flagsRight: Rate
  macroF1: Rate
  auprc: number
  ece: number
  realFlagged: number
  abstain?: number
  byState: { state: string; markets?: number; ringsFound: number }[]
  thin: string[]
}
type CropTest = { id: string; markets?: number; judged?: number; first?: string; ai?: CropAi; check?: { boards?: Validation['boards']; next?: Validation['next'] } }
const range = (r: Rate) => `${Math.round(r.lo * 100)} to ${Math.round(r.hi * 100)}%`
const METHOD = { old: 'Old method', rule: 'Our first rule', ai: 'MandiScreen AI' }
const ABOUT = { old: 'Looks only at how much a price swings', rule: 'Asks three fixed questions', ai: 'Learned to tell rings from harmless changes' }

function Bars({ name, about, rings, strong }: { name: string; about: string; rings: Rings; strong?: boolean }) {
  return (
    <div className={strong ? 'row strong' : 'row'}>
      <div><b>{name}</b><span>{about}</span></div>
      <div className="bars">
        {(['ring1', 'ring2'] as const).map((r) => (
          <div key={r} title={`${Math.round(rings[r].lo * 100)}% to ${Math.round(rings[r].hi * 100)}%, 95 times out of 100`}>
            <i className={r} style={{ width: `${rings[r].v * 80}%` }} /><span>{pc(rings[r])}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

export function How({ index }: { index: Index }) {
  const { t, lang } = useWords()
  const [got, setGot] = useState<{ example: Example; test: Validation } | 'failed' | null>(null)
  const [said, setSaid] = useState<{ yes: number; no: number; markets: number; since: string | null } | null>(null)
  useEffect(() => {
    Promise.all([load<Example>('/data/example.json'), load<Validation>('/data/validation.json')]).then(([example, test]) => setGot({ example, test }), () => setGot('failed'))
  }, [])
  // Tomato, potato and carrot: the same checks and each crop's own AI, tested on prices it never saw (pipeline/publish_crops.py).
  const [again, setAgain] = useState<CropTest[]>([])
  useEffect(() => {
    load<{ crops: typeof again }>('/data/crops/available.json').then((x) => setAgain(x.crops ?? []), () => {})
  }, [])
  useEffect(() => {
    fetch('/api/feedback').then((r) => r.json()).then(setSaid, () => {})
  }, [])
  if (!got || got === 'failed') return <main><p className="wait" role="status">{got && t('error.load')}</p></main>

  const { example: x, test } = got
  const n = (v: number) => v.toLocaleString('en-IN')
  const method = (id: 'old' | 'rule' | 'ai') => test.methods.find((m) => m.id === id)!
  // Markets, not price lists: a market that sells big and small onions has two lists.
  const count = (kind: Market['kind']) => new Set(index.markets.filter((m) => m.kind === kind).map((m) => m.place)).size
  const kinds = [
    { name: t('kind.wholesale'), markets: count('wholesale'), how: t('kinds.bid'), check: t('kinds.ai') },
    { name: t('kind.farmers'), markets: count('farmers'), how: t('kinds.board'), check: t('kinds.check') },
  ]
  const steps = [
    ['Collect', `${n(index.totals.rows)} real prices`, 'from data.gov.in'],
    ['Clean', `${n(index.totals.names)} spellings`, `joined into ${n(index.totals.markets)} markets`],
    ['Compare', 'The nearest markets', 'of the same kind, every day'],
    ['Rule out', 'Rain, supply, old prices', 'the harmless reasons'],
    ['Judge', 'AI looks for rings', 'and boards that went stale'],
    ['Explain', 'Plain words', `in ${Object.keys(LANGUAGES).length} languages, read aloud`],
  ]
  const supply = index.states.filter((s) => index.markets.some((m) => m.state === s.id && m.arrivals)).map((s) => s.name)
  const tested = test.byState.map((s) => ({ ...s, name: index.states.find((x) => x.id === s.state)?.name ?? s.state }))

  const { boards, newRing, crossCheck, labels, next } = test
  const share = (v: number) => `${Math.round(v * 100)}%`
  const boardsAgain = again.flatMap((c) => (c.check?.boards && c.check.boards.episodes >= 30 && c.check.boards.right ? [` Tested again on ${c.id}: ${pc(c.check.boards.right)} against ${share(c.check.boards.ordinary)} (${n(c.check.boards.episodes)} cases).`] : []))
  const nextAgain = again.flatMap((c) => (c.check?.next?.low && c.check.next.low.n >= 100 ? [` Tested again on ${c.id}: ${share(c.check.next.low.better / c.check.next.low.n)} against ${share(c.check.next.low.ordinary)} (${n(c.check.next.low.n)} cases).`] : []))
  const proofs = [
    crossCheck && { number: `${(crossCheck.same * 100).toFixed(1)}%`, says: 'of our prices matched a second official source', detail: `${n(crossCheck.compared)} prices compared: ${crossCheck.sources.join(', ')}` },
    boards && { number: pc(boards.right), says: `of out-of-date price boards later moved the way nearby boards had gone. For ordinary changes it is ${Math.round(boards.ordinary * 100)}%.`, detail: `${n(boards.episodes)} cases from ${n(boards.markets)} farmers' markets.${boardsAgain.join('')}` },
    next && { number: pc({ v: next.low.better / next.low.n, lo: 0, hi: 0 }), says: `of unusually low prices were higher 3 to 10 days later. On ordinary days it is ${Math.round(next.low.ordinary * 100)}%.`, detail: `${n(next.low.n)} cases, judged only with what was known on each day. This is what "Sell today or wait?" shows.${nextAgain.join('')}` },
    said && said.yes + said.no >= 10 && { number: `${Math.round((100 * said.yes) / (said.yes + said.no))}%`, says: `of ${n(said.yes + said.no)} people who answered "Was this useful?" said yes.`, detail: `Anonymous answers in the app since ${said.since}, about ${n(said.markets)} markets` },
  ].filter((p) => !!p)

  return (
    <main className="how">
      <section className="idea">
        <h1>{t('idea.title')}</h1>
        <ol>
          <li><div><Lines price={x.cases.real.p} near={x.near} label={t('idea.1')} /></div><p>{t('idea.1')}</p></li>
          <li><div><Lines price={x.cases.ring2.p} near={x.near} label={t('idea.2')} /></div><p>{t('idea.2')}</p></li>
          <li><div className="found"><FlagBadge flag={x.cases.ring2.flag} /><Meter value={x.cases.ring2.quiet} limit={test.limit} name={t('idea.3')} ends={[t('quiet.usual'), t('quiet.unusual')]} /></div><p>{t('idea.3')}</p></li>
        </ol>
      </section>

      <section>
        <h2>{t('kinds.title')}</h2>
        <div className="kinds">
          {kinds.filter((k) => k.markets).map((k) => (
            <article key={k.name} className="panel">
              <h3>{k.name} <small>{t('list.count', { n: k.markets })}</small></h3>
              <p><b>{k.how}</b></p>
              <p>{k.check}</p>
            </article>
          ))}
        </div>
      </section>

      {lang !== 'en' && <p className="soft">{t('how.english')}</p>}
      <PlantRing example={x} limit={test.limit} />

      <section>
        <h2>From price to answer</h2>
        <ol className="flow">
          {steps.map(([name, what, how]) => <li key={name}><b>{name}</b><span>{what}</span><small>{how}</small></li>)}
        </ol>
      </section>

      <section className="panel">
        <h2>Does it work? We hid rings in {n(test.blocks)} stretches of real prices</h2>
        <p className="soft">The AI first learned from {n(test.trained.blocks)} older stretches, {test.trained.from} to {test.trained.to}. These are from 2025 and 2026, and it had never seen them.</p>
        <p className="legend"><span><i className="box ring1" />Ring 1: copies the market, pays less</span><span><i className="box ring2" />Ring 2: holds one price</span></p>
        {(['old', 'ai'] as const).map((id) => <Bars key={id} name={METHOD[id]} about={ABOUT[id]} rings={method(id)} strong={id === 'ai'} />)}
        <p className="fact"><b>{pc(method('ai').innocent)}</b> of harmless changes were wrongly marked "Worth a closer look".</p>
        {labels && (
          <p className="soft">
            Found counts only "Worth a closer look". "Price not updated" is a separate label and is not counted: it came up on {share(labels.ring2.repeat)} of ring 2 stretches, and on {share(labels.real.repeat)} of real ones, because many markets do send the same price again.
          </p>
        )}
      </section>

      <section className="panel">
        <h2>The same test, state by state</h2>
        <p className="soft">These are the 2025 and 2026 stretches again, split by state.{test.newState && ` We also trained the AI without a state and then asked it about that state, for ${test.newState.states} states in turn: it found ${share(test.newState.ringsFound[0])} to ${share(test.newState.ringsFound[1])} of the rings, and ${share(test.newState.flagsRight[0])} to ${share(test.newState.flagsRight[1])} of its flags were rings.`} Tamil Nadu isn't here because its markets are all farmers' markets, which get the price board check instead.</p>
        {tested.map((s) => <Bars key={s.state} name={s.name} about={`${n(s.markets)} markets, ${n(s.blocks)} stretches`} rings={s} />)}
        <p className="callout">We planted these rings ourselves. This shows what MandiScreen can notice, not that any real market is cheating.</p>
      </section>

      {again.some((c) => c.ai) && (
        <section className="panel">
          <h2>Tomato, potato and carrot: each crop has its own AI</h2>
          <p className="soft">The onion AI is never reused. Each crop's AI learned from its own prices, {again.find((c) => c.ai)?.ai?.trained}, and was then tested the same way on 2025 and 2026 prices it had never seen, with the same kinds of planted rings.</p>
          <div className="scroll">
            <table>
              <thead><tr><th>Crop</th><th className="num">Markets judged</th><th className="num">Stretches tested</th><th className="num">Rings found</th><th className="num">Flags that were rings</th><th className="num">Real prices flagged</th><th className="num">Macro-F1</th></tr></thead>
              <tbody>
                {again.flatMap((c) => (c.ai ? [
                  <tr key={c.id}>
                    <td>{t(`crop.${c.id}` as Key)}</td>
                    <td className="num">{n(c.judged ?? 0)}<small>of {n(c.markets ?? 0)}</small></td>
                    <td className="num">{n(c.ai.blocks)}</td>
                    <td className="num">{pc(c.ai.ringsFound)}<small>{range(c.ai.ringsFound)}</small></td>
                    <td className="num">{pc(c.ai.flagsRight)}<small>{range(c.ai.flagsRight)}</small></td>
                    <td className="num">{share(c.ai.realFlagged)}</td>
                    <td className="num">{c.ai.macroF1.v.toFixed(2)}<small>{c.ai.macroF1.lo.toFixed(2)} to {c.ai.macroF1.hi.toFixed(2)}</small></td>
                  </tr>,
                ] : []))}
              </tbody>
            </table>
          </div>
          <details>
            <summary>Rings found in each state</summary>
            <div className="scroll">
              <table>
                <thead><tr><th>Crop</th>{index.states.map((s) => <th key={s.id} className="num">{s.name}</th>)}</tr></thead>
                <tbody>
                  {again.flatMap((c) => (c.ai ? [
                    <tr key={c.id}>
                      <td>{t(`crop.${c.id}` as Key)}</td>
                      {index.states.map((s) => {
                        const got = c.ai!.byState.find((x) => x.state === s.id)
                        return <td key={s.id} className="num">{c.ai!.thin.includes(s.id) ? <small>not sure</small> : got ? share(got.ringsFound) : '-'}</td>
                      })}
                    </tr>,
                  ] : []))}
                </tbody>
              </table>
            </div>
            <p className="soft">"Not sure": the state has too few wholesale markets for its own limit, so the AI abstains there instead of guessing. Farmers' markets get the price board check.</p>
          </details>
          <p className="callout">We planted these rings ourselves. This shows what MandiScreen can notice, not that any real market is cheating.</p>
        </section>
      )}

      {proofs.length > 0 && (
        <section>
          <h2>More checks</h2>
          <div className="proofs">
            {proofs.map((p) => (
              <article key={p.says} className="panel">
                <b>{p.number}</b>
                <p>{p.says}</p>
                <small>{p.detail}</small>
              </article>
            ))}
          </div>
        </section>
      )}

      <section className="limits">
        <h2>What it can't do</h2>
        <ul>
          <li><b>Prove anything.</b> A flag means "ask first".</li>
          {test.case && (
            <li>
              <b>Catch a long habit.</b> A real-world test: on {new Date(`${test.case.claim.date}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' })} the secretary of {test.case.market}'s market yard told <a href={test.case.claim.url} target="_blank" rel="noreferrer">{test.case.claim.source}</a> that traders usually collude to keep onion prices low. Our AI, retrained without any market in {index.states.find((s) => s.id === test.case!.trainedWithout)?.name ?? test.case.trainedWithout}, {test.case.flagged ? 'flagged' : 'did not flag'} {test.case.market} then{test.case.block ? `: the stretch around that date was quieter than only ${Math.round(test.case.block.score)} of 100 normal periods` : ''}. Each market is compared with its own past, so a long habit leaves little mark. A flag means "ask first"; no flag does not mean "all clear".
            </li>
          )}
          <li><b>Catch weak rings well.</b> It spots {[...new Set([pc(test.strength.weak.ring1), pc(test.strength.weak.ring2)])].join(' and ')} of them.</li>
          {newRing && <li><b>Catch every new kind of ring.</b> Without being taught, it finds {pc(newRing.ring2)} of rings that hold a price and {pc(newRing.ring1)} of rings that copy the market.</li>}
          <li><b>See a ring that covers a whole region, or never stops.</b> There is nothing normal to compare it with.</li>
          <li><b>Know the supply everywhere.</b> {supply.length ? `Only ${supply.join(', ')} publish daily arrivals openly.` : "The open feed doesn't say how many onions arrived."}</li>
        </ul>
        <details>
          <summary>All test results</summary>
          <div className="scroll">
            <table>
              <thead><tr><th>Method</th><th className="num">Ring 1</th><th className="num">Ring 2</th><th className="num">Harmless changes flagged</th><th className="num">Real prices flagged</th></tr></thead>
              <tbody>
                {test.methods.map((m) => <tr key={m.id}><td>{METHOD[m.id]}</td>{[m.ring1, m.ring2, m.innocent, m.real].map((r, i) => <td key={i} className="num">{pc(r)}<small>{Math.round(r.lo * 100)} to {Math.round(r.hi * 100)}%</small></td>)}</tr>)}
                {(['weak', 'medium', 'strong'] as const).map((s) => <tr key={s}><td>AI, {s} rings</td><td className="num">{pc(test.strength[s].ring1)}</td><td className="num">{pc(test.strength[s].ring2)}</td><td /><td /></tr>)}
              </tbody>
            </table>
          </div>
          <p className="soft">Weak, medium and strong rings cut price movement by 50%, 70% and 90%. Small figures show the range we would expect 95 times out of 100.</p>
        </details>
        <details>
          <summary>Problems we fixed in the data</summary>
          <ul>
            <li>Markets and even a state change names. We joined {n(index.totals.names)} spellings into {n(index.totals.markets)} markets.</li>
            <li>Big and small onions sell at very different prices, so we never mix them.</li>
            <li>Farmers' markets post an official price above the wholesale rate, so we compare them only with each other.</li>
            <li>{n(index.totals.rejected)} impossible prices were removed.</li>
          </ul>
        </details>
        <details>
          <summary>Research behind it</summary>
          <ul>
            <li><a href="https://www.ftc.gov/reports/variance-screen-collusion">A variance screen for collusion</a>: when a ring of fish sellers broke up, prices fell 16% and began to swing far more.</li>
            <li><a href="https://econpapers.repec.org/RePEc:eee:indorg:v:65:y:2019:i:c:p:277-301">Huber and Imhof, 2019</a>: machine learning on such screens can flag bid-rigging.</li>
            <li><a href="https://ideas.repec.org/a/oup/ajagec/v86y2004i1p236-253.html">Banerji and Meenakshi, 2004</a>: found buyer rings in North Indian wheat mandis.</li>
          </ul>
        </details>
      </section>
    </main>
  )
}
