import { useEffect, useMemo, useRef, useState } from 'react'
import { FlagBadge } from './Cards'
import { CropSwitch } from './Crops'
import { Icon } from './Icon'
import { FRESH_DAYS, GROUPS, inGroup, isFlagged, kilo, load, patternOf, spotOf, type Crop, type Group, type Index, type Market, type Outline } from './data'
import { useWords, type Key } from './i18n'
import { flagKey, useGapText, useNames, useWhere, VERDICT } from './sentences'

const WIDTH = 600
const SAME = 10

/** Nearby markets within 10% count as "about the same". */
function levelOf(m: Market) {
  if (m.daysOld > FRESH_DAYS || m.gapPct == null) return 'old'
  return m.gapPct <= -SAME ? 'below' : m.gapPct >= SAME ? 'above' : 'same'
}

type Dot = { market: Market; x: number; y: number }

/** A flat map is fine at this size, as long as east-west distances shrink with latitude. */
function project(outlines: Outline[], markets: Market[]) {
  const points = outlines.flatMap((o) => o.rings.flat())
  const lon = points.map((p) => p[0])
  const lat = points.map((p) => p[1])
  const [west, east, south, north] = [Math.min(...lon), Math.max(...lon), Math.min(...lat), Math.max(...lat)]
  const squash = Math.cos((((south + north) / 2) * Math.PI) / 180)
  const scale = (WIDTH - 40) / ((east - west) * squash)
  const x = (v: number) => 20 + (v - west) * squash * scale
  const y = (v: number) => 20 + (north - v) * scale
  // Markets that share a district town would hide each other, so fan them out a little.
  const used = new Map<string, number>()
  const dots = markets.flatMap<Dot>((market) => {
    const spot = spotOf(market)
    if (!spot) return []
    const key = `${spot.lat},${spot.lon}`
    const n = used.get(key) ?? 0
    used.set(key, n + 1)
    const away = n ? 9 * Math.sqrt(n) : 0
    return [{ market, x: x(spot.lon) + away * Math.cos(n * 2.4), y: y(spot.lat) + away * Math.sin(n * 2.4) }]
  })
  const shapes = outlines.map((o) => ({ id: o.id, name: o.name, d: o.rings.map((r) => `${r.map(([a, b], i) => `${i ? 'L' : 'M'}${x(a).toFixed(1)} ${y(b).toFixed(1)}`).join('')}Z`).join('') }))
  return { dots, shapes, height: (north - south) * scale + 40 }
}

type SortKey = 'name' | 'price' | 'gapPct' | 'quiet'

export function MapPage({ index, crop, crops, setCrop }: { index: Index; crop: Crop; crops: readonly Crop[]; setCrop: (c: Crop) => void }) {
  const { t, day, lang } = useWords()
  const gapText = useGapText()
  const names = useNames()
  const where = useWhere()
  const cropWord = lang === 'en' ? t(`crop.${crop}` as Key).toLowerCase() : t(`crop.${crop}` as Key)
  const title = crop === 'onion' ? t('map.title') : t('map.title.crop', { crop: cropWord })
  const [outlines, setOutlines] = useState<Outline[]>([])
  const [state, setState] = useState('')
  // For tomato, potato and carrot every market holds the crop's name here, so start there.
  const [onion, setOnion] = useState<Market['onion']>(crop === 'onion' ? 'big' : crop)
  const [active, setActive] = useState<Market | null>(null)
  // Every crop has its own checks now: the most unusual first.
  const [sort, setSort] = useState<{ key: SortKey; up: boolean }>({ key: 'quiet', up: false })
  const [all, setAll] = useState(false)
  const [only, setOnly] = useState<Group | null>(null)
  const svg = useRef<SVGSVGElement>(null)

  useEffect(() => {
    load<{ states: Outline[] }>('/data/states.json').then((x) => setOutlines(x.states), () => {})
  }, [])

  const inState = useMemo(() => index.markets.filter((m) => !state || m.state === state), [index, state])
  const ofKind = useMemo(() => inState.filter((m) => m.onion === onion), [inState, onion])
  const markets = useMemo(() => ofKind.filter((m) => (!only || inGroup(m, only))), [ofKind, only])
  const label = (g: Group) => t(g === 'low' || g === 'high' ? VERDICT[g] : flagKey('wholesale', g))
  const groups = GROUPS.map((id) => ({ id, n: ofKind.filter((m) => inGroup(m, id)).length })).filter((g) => g.n > 0 || g.id === only)
  const listText = only && [`MandiScreen: ${title}. ${label(only)} (${day(index.asOf)})`, ...markets.slice(0, 20).map((m) => `• ${names(m).main}, ${where.district(m)}: ${t('price.kilo', { price: kilo(m.price) })}${m.gapPct == null ? '' : `, ${gapText(m)}`}`), location.href].join('\n')
  const map = useMemo(() => {
    const shown = outlines.filter((o) => !state || o.id === state)
    return shown.length ? project(shown, markets) : null
  }, [outlines, state, markets])

  const value = (m: Market) => (sort.key === 'quiet' ? (m.flag === 'weak' ? null : patternOf(m) + (isFlagged(m) ? 200 : 0)) : m[sort.key])
  const rows = [...markets].sort((a, b) => {
    const x = value(a)
    const y = value(b)
    if (x == null || y == null) return x == null ? (y == null ? 0 : 1) : -1
    return (typeof x === 'string' ? x.localeCompare(y as string) : x - (y as number)) * (sort.up ? 1 : -1)
  })

  const pick = (e: React.PointerEvent) => {
    const frame = svg.current?.getScreenCTM()
    if (!map || !frame) return
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(frame.inverse())
    const near = map.dots.reduce<{ dot: Dot | null; far: number }>((best, dot) => {
      const far = Math.hypot(dot.x - p.x, dot.y - p.y)
      return far < best.far ? { dot, far } : best
    }, { dot: null, far: 22 })
    if (near.dot) setActive(near.dot.market)
  }
  const key = (e: React.KeyboardEvent) => {
    if (!map) return
    const at = map.dots.findIndex((d) => d.market.id === shown?.id)
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key]
    if (step) {
      e.preventDefault()
      setActive(map.dots[(at + step + map.dots.length) % map.dots.length].market)
    } else if (e.key === 'Enter' && shown) location.hash = `#/market/${shown.id}`
  }
  const choose = (s: string) => {
    setState(s)
    setActive(null)
    setAll(false)
  }
  const head = (k: SortKey, label: Key, cls = '') => (
    <th className={cls} aria-sort={sort.key === k ? (sort.up ? 'ascending' : 'descending') : 'none'}>
      <button onClick={() => setSort({ key: k, up: sort.key === k ? !sort.up : k === 'name' || k === 'gapPct' })}>{t(label)}<i aria-hidden="true">{sort.key === k ? (sort.up ? '▲' : '▼') : ''}</i></button>
    </th>
  )
  // Something is always selected, so the panel beside the map never jumps or sits empty.
  const shown = markets.find((m) => m.id === active?.id) ?? rows[0]
  const spot = map?.dots.find((d) => d.market.id === shown?.id)

  return (
    <main className="map-page">
      <div className="title">
        <CropSwitch crop={crop} crops={crops} setCrop={setCrop} plain />
        <h1 className="map-title">{title}</h1>
        {inState.some((m) => m.onion === 'small') && (
          <div className="switch plain" role="group">
            {(['big', 'small'] as const).map((o) => <button key={o} aria-pressed={onion === o} onClick={() => setOnion(o)}>{t(`onion.${o}`)}</button>)}
          </div>
        )}
      </div>
      <div className="chips" role="group" aria-label={t('find.state')}>
        <button aria-pressed={!state} onClick={() => choose('')}>{t('find.all')} <b>{index.markets.filter((m) => m.onion === onion).length}</b></button>
        {index.states.filter((s) => s.markets > 0).map((s) => <button key={s.id} aria-pressed={state === s.id} onClick={() => choose(s.id)}>{t(`state.${s.id}` as Key)} <b>{index.markets.filter((m) => m.state === s.id && m.onion === onion).length}</b></button>)}
      </div>
      <div className="tiles" role="group" aria-label={t('map.groups')}>
        {groups.map((g) => (
          <button key={g.id} className={g.id} aria-pressed={only === g.id} onClick={() => setOnly(only === g.id ? null : g.id)}>
            <b>{g.n}</b><span><Icon name={g.id} />{label(g.id)}</span>
          </button>
        ))}
      </div>
      {listText && markets.length > 0 && <a className="button share-list" target="_blank" rel="noreferrer" href={`https://wa.me/?text=${encodeURIComponent(listText)}`}><Icon name="share" />{t('map.share')}</a>}
      {index.states.filter((s) => s.id === state && s.thin).map((s) => <p key={s.id} className="stale">{crop === 'onion' ? t('state.thin', { n: s.markets }) : t('state.thin.crop', { n: s.markets, crop: cropWord })}</p>)}

      <div className="map-grid">
        <section className="panel map">
          {map && (
            <svg ref={svg} viewBox={`0 0 ${WIDTH} ${map.height.toFixed(0)}`} tabIndex={0} role="img" aria-label={`${title}. ${t('list.count', { n: map.dots.length })}.`} onPointerMove={pick} onPointerDown={pick} onKeyDown={key}>
              {map.shapes.map((s) => <path key={s.id} className="land" d={s.d} />)}
              {map.dots.map(({ market: m, x, y }) => (
                <g key={m.id} transform={`translate(${x.toFixed(1)} ${y.toFixed(1)})`} className={`dot ${levelOf(m)}`}>
                  {isFlagged(m) && <circle className="halo" r={state ? 11 : 8.5} />}
                  <circle r={state ? 6.5 : 4.8} />
                </g>
              ))}
              {spot && <circle className="picked" cx={spot.x} cy={spot.y} r={state ? 15 : 12} />}
            </svg>
          )}
          <div className="map-side">
            {shown && (
              <div className="picked-card" aria-live="polite">
                <b>{names(shown).main}</b>
                {names(shown).other && <span>{names(shown).other}</span>}
                <strong>{t('price.kilo', { price: kilo(shown.price) })}</strong>
                {shown.gapPct != null && <span>{gapText(shown)}</span>}
                {isFlagged(shown) && <FlagBadge flag={shown.flag} kind={shown.kind} />}
                <a href={`#/market/${shown.id}`}>{t('map.open')}</a>
              </div>
            )}
            <p className="legend">
              <span><i className="dot below" />{t('map.low')}</span>
              <span><i className="dot same" />{t('map.same')}</span>
              <span><i className="dot above" />{t('map.high')}</span>
              <span><i className="dot halo" />{t('map.look')}</span>
            </p>
          </div>
        </section>

        <section className="panel list">
          <table>
            <thead>
              <tr>{head('name', 'find.market')}{head('price', 'list.price', 'num')}{head('gapPct', 'list.gap', 'num')}{head('quiet', 'list.pattern', 'num')}</tr>
            </thead>
            <tbody>
              {(all ? rows : rows.slice(0, 40)).map((m) => (
                <tr key={m.id} onPointerEnter={() => setActive(m)}>
                  <td><a href={`#/market/${m.id}`}>{names(m).main}</a><small>{where.district(m)}{m.daysOld > FRESH_DAYS && `, ${day(m.date)}`}</small></td>
                  <td className="num">{kilo(m.price)}</td>
                  <td className="num">{m.gapPct == null ? '–' : `${m.gapPct > 0 ? '+' : ''}${Math.round(m.gapPct)}%`}</td>
                  <td className="num"><span className={isFlagged(m) ? 'flagged' : 'calm'} title={t(flagKey(m.kind, m.flag))}><Icon name={m.flag} /><span className="sr">{t(flagKey(m.kind, m.flag))}</span></span></td>
                </tr>
              ))}
            </tbody>
          </table>
          {!all && rows.length > 40 && <button className="button" onClick={() => setAll(true)}>{t('list.more')} ({rows.length})</button>}
        </section>
      </div>
    </main>
  )
}
