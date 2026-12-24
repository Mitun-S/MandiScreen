import { useEffect, useState } from 'react'
import { FlagBadge } from './Cards'
import { Lines } from './Lines'
import { Meter } from './Meter'
import { PlantRing } from './PlantRing'
import { apiPath, CROPS, load, serverFeatures, type Coverage, type Crop, type CropAi, type Example, type Index, type Market, type Rate, type Rings, type Validation } from './data'
import { LANGUAGES, useWords, type Key } from './i18n'

const share = (v: number) => `${Math.round(v * 100)}%`
const pc = (r: Rate) => share(r.v)
const n = (v: number) => v.toLocaleString('en-IN')

type CropTest = { id: Crop; markets: number; judged: number; ai?: CropAi; check?: { boards?: Validation['boards']; next?: Validation['next'] } }

function Bars({ name, about, rings, strong }: { name: string; about: string; rings: Rings; strong?: boolean }) {
  const { t } = useWords()
  return (
    <div className={strong ? 'row strong' : 'row'}>
      <div><b>{name}</b><span>{about}</span></div>
      <div className="bars">
        {(['ring1', 'ring2'] as const).map((r) => (
          <div key={r} title={t('h.to', { a: Math.round(rings[r].lo * 100), b: share(rings[r].hi) })}>
            <i className={r} style={{ width: `${rings[r].v * 80}%` }} /><span>{pc(rings[r])}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

/** Crop by state: how many markets sent a price in the last 30 days, and how many of them are judged. */
function Covered({ cover }: { cover: Coverage }) {
  const { t, day } = useWords()
  const states = [...new Set(cover.cells.map((c) => c.state))]
  const sum = (crop: Crop, get: (c: Coverage['cells'][number]) => number) => cover.cells.filter((c) => c.crop === crop).reduce((a, c) => a + get(c), 0)
  const why = (['days', 'middle', 'rare', 'alone'] as const).map((k) => ({ k, n: cover.cells.reduce((a, c) => a + (c.notYet[k] ?? 0), 0) })).filter((x) => x.n > 0)
  return (
    <section className="panel" id="covered">
      <h2>{t('cover.title')}</h2>
      <p className="soft">{t('cover.intro')}</p>
      <div className="scroll">
        <table>
          <thead><tr><th>{t('find.state')}</th>{CROPS.map((c) => <th key={c} className="num">{t(`crop.${c}`)}</th>)}</tr></thead>
          <tbody>
            {states.map((s) => (
              <tr key={s}>
                <th scope="row">{t(`state.${s}` as Key)}</th>
                {CROPS.map((c) => {
                  const cell = cover.cells.find((x) => x.crop === c && x.state === s)
                  return <td key={c} className="num">{cell?.live ? <>{n(cell.judged)}<small>{t('h.of', { n: n(cell.live) })}</small></> : '–'}</td>
                })}
              </tr>
            ))}
            <tr><th scope="row">{t('find.all')}</th>{CROPS.map((c) => <td key={c} className="num"><b>{n(sum(c, (x) => x.judged))}</b><small>{t('h.of', { n: n(sum(c, (x) => x.live)) })}</small></td>)}</tr>
            <tr><th scope="row">{t('cover.date')}</th>{CROPS.map((c) => <td key={c} className="num">{day(cover.asOf[c], false)}</td>)}</tr>
          </tbody>
        </table>
      </div>
      <p className="soft">{t('cover.why')} {why.map((x) => t(`cover.${x.k}`, { n: n(x.n) })).join(', ')}. {t('cover.stopped', { n: n(cover.cells.reduce((a, c) => a + c.stopped, 0)) })}</p>
    </section>
  )
}

export function How({ index }: { index: Index }) {
  const { t, rich, day } = useWords()
  const [got, setGot] = useState<{ example: Example; test: Validation } | 'failed' | null>(null)
  const [said, setSaid] = useState<{ yes: number; no: number; markets: number; since: string | null } | null>(null)
  useEffect(() => {
    Promise.all([load<Example>('/data/example.json'), load<Validation>('/data/validation.json')]).then(([example, test]) => setGot({ example, test }), () => setGot('failed'))
  }, [])
  const [others, setOthers] = useState<CropTest[]>([])
  const [cover, setCover] = useState<Coverage | null>(null)
  useEffect(() => {
    load<{ crops: CropTest[] }>('/data/crops/available.json').then((x) => setOthers(x.crops), () => {})
    load<Coverage>('/data/coverage.json').then(setCover, () => {})
    serverFeatures().then((f) => {
      if (f.votes) fetch(apiPath(f, 'feedback')).then((r) => r.json()).then(setSaid, () => {})
    })
  }, [])
  if (!got || got === 'failed') return <main><p className="wait" role="status">{got && t('error.load')}</p></main>

  const { example: x, test } = got
  const range = (r: Rate) => t('h.to', { a: Math.round(r.lo * 100), b: share(r.hi) })
  const method = (id: 'old' | 'rule' | 'ai') => test.methods.find((m) => m.id === id)!
  // Markets, not price lists: a market that sells big and small onions has two lists.
  const count = (kind: Market['kind']) => new Set(index.markets.filter((m) => m.kind === kind).map((m) => m.place)).size
  const kinds = [
    { name: t('kind.wholesale'), markets: count('wholesale'), how: t('kinds.bid'), check: t('kinds.ai') },
    { name: t('kind.farmers'), markets: count('farmers'), how: t('kinds.board'), check: t('kinds.check') },
  ]
  const steps: [Key, string][] = [
    ['step.1', t('step.1.says', { n: n(index.totals.rows) })],
    ['step.2', t('step.2.says', { n: n(index.totals.names), m: n(index.totals.markets + index.totals.stopped) })],
    ['step.3', t('step.3.says')],
    ['step.4', t('step.4.says')],
    ['step.5', t('step.5.says')],
    ['step.6', t('step.6.says', { n: Object.keys(LANGUAGES).length })],
  ]
  const supply = index.states.filter((s) => index.markets.some((m) => m.state === s.id && m.arrivals)).map((s) => t(`state.${s.id}` as Key))
  const { boards, newRing, crossCheck, labels, next, newState } = test
  const crops: CropTest[] = [{ id: 'onion', markets: index.markets.length, judged: index.markets.filter((m) => m.flag !== 'weak').length, ai: test.ai, check: { boards, next } }, ...others]
  // The same two checks looked back at for every crop: how often they were right, against ordinary days.
  const again = (get: (c: CropTest) => { right: number; ordinary: number; cases: number } | null) =>
    crops.flatMap((c) => {
      const x = get(c)
      return x && x.cases >= 30 ? [t('proof.again', { crop: t(`crop.${c.id}`), a: share(x.right), b: share(x.ordinary), n: n(x.cases) })] : []
    })
  const proofs = [
    crossCheck && { number: `${(crossCheck.same * 100).toFixed(1)}%`, says: t('proof.source'), detail: [t('proof.source.detail', { n: n(crossCheck.compared), sources: crossCheck.sources.join(', ') })] },
    boards && { number: pc(boards.right), says: t('proof.board', { p: share(boards.ordinary) }), detail: again((c) => (c.check?.boards ? { right: c.check.boards.right.v, ordinary: c.check.boards.ordinary, cases: c.check.boards.episodes } : null)) },
    next && { number: share(next.low.better / next.low.n), says: t('proof.next', { p: share(next.low.ordinary) }), detail: again((c) => (c.check?.next ? { right: c.check.next.low.better / c.check.next.low.n, ordinary: c.check.next.low.ordinary, cases: c.check.next.low.n } : null)) },
    said && said.yes + said.no >= 10 && { number: share(said.yes / (said.yes + said.no)), says: t('proof.votes', { n: n(said.yes + said.no), ask: t('fb.ask') }), detail: [] },
  ].filter((p) => !!p)
  const story = test.case && !test.case.flagged ? test.case : null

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

      <PlantRing example={x} limit={test.limit} />

      <section>
        <h2>{t('step.title')}</h2>
        <ol className="flow">{steps.map(([name, says]) => <li key={name}><b>{t(name)}</b><span>{says}</span></li>)}</ol>
      </section>

      <section className="panel">
        <h2>{t('test.title', { n: n(test.blocks) })}</h2>
        <p className="soft">{t('test.intro', { n: n(test.trained.blocks), from: test.trained.from, to: test.trained.to })}</p>
        <p className="legend"><span><i className="box ring1" />{t('test.ring1')}</span><span><i className="box ring2" />{t('test.ring2')}</span></p>
        {(['old', 'ai'] as const).map((id) => <Bars key={id} name={t(`h.${id}`)} about={t(`h.${id}.about`)} rings={method(id)} strong={id === 'ai'} />)}
        <p className="fact">{rich('test.false', { p: <b>{pc(method('ai').innocent)}</b>, look: t('quiet.look') })}</p>
        {labels && <p className="soft">{t('test.labels', { look: t('quiet.look'), repeat: t('quiet.repeat'), a: share(labels.ring2.repeat), b: share(labels.real.repeat) })}</p>}
      </section>

      <section className="panel" id="crops">
        <h2>{t('crops.title')}</h2>
        <p className="soft">{t('crops.intro', { years: `${test.trained.from}–${test.trained.to}` })}</p>
        <div className="scroll">
          <table>
            <thead><tr><th>{t('crop.pick')}</th><th className="num">{t('crops.judged')}</th><th className="num">{t('crops.tested')}</th><th className="num">{t('crops.found')}</th><th className="num">{t('crops.right')}</th><th className="num">{t('crops.real')}</th><th className="num">{t('crops.f1')}</th></tr></thead>
            <tbody>
              {crops.map(({ id, markets, judged, ai }) => ai && (
                <tr key={id}>
                  <th scope="row">{t(`crop.${id}`)}</th>
                  <td className="num">{n(judged)}<small>{t('h.of', { n: n(markets) })}</small></td>
                  <td className="num">{n(ai.blocks)}</td>
                  <td className="num">{pc(ai.ringsFound)}<small>{range(ai.ringsFound)}</small></td>
                  <td className="num">{pc(ai.flagsRight)}<small>{range(ai.flagsRight)}</small></td>
                  <td className="num">{share(ai.realFlagged)}</td>
                  <td className="num">{ai.macroF1.v.toFixed(2)}<small>{t('h.to', { a: ai.macroF1.lo.toFixed(2), b: ai.macroF1.hi.toFixed(2) })}</small></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <h3>{t('crops.states')}</h3>
        <div className="scroll">
          <table>
            <thead><tr><th>{t('find.state')}</th>{crops.map((c) => <th key={c.id} className="num">{t(`crop.${c.id}`)}</th>)}</tr></thead>
            <tbody>
              {index.states.map((s) => (
                <tr key={s.id}>
                  <th scope="row">{t(`state.${s.id}` as Key)}</th>
                  {crops.map(({ id, ai }) => {
                    const state = ai?.byState.find((x) => x.state === s.id)
                    return <td key={id} className="num">{state && !ai?.thin.includes(s.id) ? share(state.ringsFound) : <small>{t('crops.unsure')}</small>}</td>
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="soft">{t('crops.unsure.why', { unsure: t('crops.unsure') })}</p>
        {newState && <p className="soft">{t('crops.unseen', { n: newState.states, a: share(newState.ringsFound[0]), b: share(newState.ringsFound[1]), c: share(newState.flagsRight[0]), d: share(newState.flagsRight[1]) })}</p>}
        <p className="callout">{t('test.planted')}</p>
      </section>

      {cover && <Covered cover={cover} />}

      <section>
        <h2>{t('proof.title')}</h2>
        <div className="proofs">
          {proofs.map((p) => (
            <article key={p.says} className="panel">
              <b>{p.number}</b>
              <p>{p.says}</p>
              {p.detail.map((d) => <small key={d}>{d}</small>)}
            </article>
          ))}
        </div>
      </section>

      <section className="limits">
        <h2>{t('limit.title')}</h2>
        <ul>
          <li><b>{t('limit.prove')}</b> {t('limit.prove.says')}</li>
          {story && (
            <li>
              <b>{t('limit.habit')}</b>{' '}
              {rich('limit.habit.says', {
                date: day(story.claim.date),
                state: t(`state.${story.trainedWithout}` as Key),
                market: story.market,
                source: <a href={story.claim.url} target="_blank" rel="noreferrer">{story.claim.source}</a>,
              })}
            </li>
          )}
          <li><b>{t('limit.weak')}</b> {t('limit.weak.says', { a: pc(test.strength.weak.ring1), b: pc(test.strength.weak.ring2) })}</li>
          {newRing && <li><b>{t('limit.new')}</b> {t('limit.new.says', { a: pc(newRing.ring2), b: pc(newRing.ring1) })}</li>}
          <li><b>{t('limit.whole')}</b> {t('limit.whole.says')}</li>
          {supply.length > 0 && <li><b>{t('limit.supply')}</b> {t('limit.supply.says', { states: supply.join(', ') })}</li>}
        </ul>
        <details>
          <summary>{t('all.title')}</summary>
          <div className="scroll">
            <table>
              <thead><tr><th>{t('all.method')}</th><th className="num">{t('all.ring', { n: 1 })}</th><th className="num">{t('all.ring', { n: 2 })}</th><th className="num">{t('all.harmless')}</th><th className="num">{t('crops.real')}</th></tr></thead>
              <tbody>
                {test.methods.map((m) => <tr key={m.id}><th scope="row">{t(`h.${m.id}`)}</th>{[m.ring1, m.ring2, m.innocent, m.real].map((r, i) => <td key={i} className="num">{pc(r)}<small>{range(r)}</small></td>)}</tr>)}
                {(['weak', 'medium', 'strong'] as const).map((s) => <tr key={s}><th scope="row">{t(`all.${s}`)}</th><td className="num">{pc(test.strength[s].ring1)}</td><td className="num">{pc(test.strength[s].ring2)}</td><td /><td /></tr>)}
              </tbody>
            </table>
          </div>
          <p className="soft">{t('all.note')}</p>
        </details>
        <details>
          <summary>{t('fix.title')}</summary>
          <ul>
            <li>{t('fix.names', { n: n(index.totals.names), m: n(index.totals.markets + index.totals.stopped) })}</li>
            <li>{t('fix.size')}</li>
            <li>{t('fix.board')}</li>
            <li>{t('fix.middle')}</li>
            <li>{t('fix.wrong', { n: n(index.totals.rejected) })}</li>
          </ul>
        </details>
        <details>
          <summary>{t('read.title')}</summary>
          <ul>
            <li><a href="https://www.ftc.gov/reports/variance-screen-collusion">A variance screen for collusion</a>: {t('read.1')}</li>
            <li><a href="https://econpapers.repec.org/RePEc:eee:indorg:v:65:y:2019:i:c:p:277-301">Huber and Imhof, 2019</a>: {t('read.2')}</li>
            <li><a href="https://ideas.repec.org/a/oup/ajagec/v86y2004i1p236-253.html">Banerji and Meenakshi, 2004</a>: {t('read.3')}</li>
          </ul>
        </details>
      </section>
    </main>
  )
}
