import { useEffect, useId, useMemo, useRef, useState } from 'react'
import Chart from './Chart'
import { Meter } from './Meter'
import { Badge } from './Badge'
import { betterNearby, day, FRESH_DAYS, gapWords, load, REACH_KM, rupees, type Mandi, type Series, type Snapshot } from './data'

function Search({ mandis, current }: { mandis: Mandi[]; current: Mandi }) {
  const id = useId()
  const input = useRef<HTMLInputElement>(null)
  const [text, setText] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)

  const found = useMemo(() => {
    const want = text.trim().toLowerCase()
    return [...mandis]
      .sort((a, b) => a.name.localeCompare(b.name))
      .filter((m) => !want || m.name.toLowerCase().includes(want) || m.district.toLowerCase().includes(want))
  }, [mandis, text])

  const choose = (m: Mandi) => {
    location.hash = `#/mandi/${m.id}`
    setText('')
    setOpen(false)
    input.current?.blur()
  }
  const key = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      setOpen(true)
      setActive((i) => Math.max(0, Math.min(found.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1))))
    } else if (e.key === 'Enter' && found[active]) choose(found[active])
    else if (e.key === 'Escape') setOpen(false)
  }

  return (
    <div className="search">
      <label htmlFor={id}>Which mandi are you selling at?</label>
      <input
        ref={input}
        id={id}
        role="combobox"
        aria-expanded={open}
        aria-controls={`${id}-list`}
        aria-activedescendant={open && found[active] ? `${id}-${found[active].id}` : undefined}
        autoComplete="off"
        placeholder={`${current.name}, ${current.district}`}
        value={text}
        onChange={(e) => {
          setText(e.target.value)
          setActive(0)
          setOpen(true)
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={key}
      />
      {open && (
        <ul id={`${id}-list`} role="listbox" onPointerDown={(e) => e.preventDefault()}>
          {found.map((m, i) => (
            <li key={m.id} id={`${id}-${m.id}`} role="option" aria-selected={i === active} onClick={() => choose(m)}>
              <b>{m.name}</b> <span>{m.district}</span>
            </li>
          ))}
          {!found.length && <li className="none">No mandi matches "{text}". Try the town or district name.</li>}
        </ul>
      )}
    </div>
  )
}

/** Is the latest price low or good for this particular mandi? */
function ForThisMandi({ mandi }: { mandi: Mandi }) {
  if (mandi.betterDays == null || mandi.usualGapPct == null) return null
  const n = Math.round(Math.abs(mandi.usualGapPct))
  const usual = n ? `Usually ${n}% ${mandi.usualGapPct > 0 ? 'above' : 'below'}.` : 'Usually level.'
  if (mandi.betterDays >= 0.9) return <p className="alert">Low, even for this mandi. {usual}</p>
  if (mandi.betterDays <= 0.1) return <p className="good">Good for this mandi. {usual}</p>
  return <p className="per">In the usual range for this mandi. {usual}</p>
}

/** Shares the price as a short message, or copies it where the share sheet is missing. */
function Share({ mandi }: { mandi: Mandi }) {
  const [copied, setCopied] = useState(false)
  const compare = mandi.gapPct == null ? '' : `, ${gapWords(mandi.gapPct).toLowerCase()} the typical Maharashtra price`
  const text = `${mandi.name} onion price: ${rupees(mandi.price)} per quintal on ${day(mandi.date)}${compare}. https://mandiscreen.pages.dev/#/mandi/${mandi.id}`

  const share = async () => {
    try {
      if (navigator.share) await navigator.share({ text })
      else {
        await navigator.clipboard.writeText(text)
        setCopied(true)
        setTimeout(() => setCopied(false), 2000)
      }
    } catch {
      // The share sheet was closed, or the browser blocked the clipboard. Nothing to report.
    }
  }

  return <button className="share" onClick={share}>{copied ? 'Copied' : 'Share this price'}</button>
}

export default function Home({ snap, id }: { snap: Snapshot; id?: string }) {
  const mandi = snap.mandis.find((m) => m.id === id)
  const shown = mandi ?? snap.mandis[0]
  const [series, setSeries] = useState<{ id: string; data: Series } | null>(null)
  const [failedId, setFailedId] = useState<string | null>(null)
  const failed = failedId === shown.id
  const [live, setLive] = useState<{ id: string; price: number; date: string } | null>(null)

  // Extra only: the page never waits for this, and shows nothing if it fails.
  useEffect(() => {
    let on = true
    fetch(`/api/live?mandi=${shown.id}`)
      .then((r) => r.json())
      .then((x) => on && x.price && x.date > shown.date && setLive({ id: shown.id, price: x.price, date: x.date }))
      .catch(() => {})
    return () => {
      on = false
    }
  }, [shown.id, shown.date])

  useEffect(() => {
    let live = true
    load<Series>(`/data/series/${shown.id}.json`)
      .then((data) => live && setSeries({ id: shown.id, data }))
      .catch(() => live && setFailedId(shown.id))
    return () => {
      live = false
    }
  }, [shown.id])

  const better = betterNearby(shown, snap.mandis)
  const fresh = shown.daysOld <= FRESH_DAYS

  return (
    <main>
      <section className="ask">
        <h1>Is this onion price fair?</h1>
        <p>If buyers secretly agree, a price sits low and goes quiet. We check {snap.mandis.length} mandis for both. <a href="#/test">See how</a></p>
        <Search mandis={snap.mandis} current={shown} />
        {id && !mandi && <p className="alert" role="alert">We don't have a mandi called "{id}". Showing {shown.name} instead.</p>}
      </section>

      <section className="board" aria-label={`Result for ${shown.name}`}>
        <div className="price">
          <h2>{shown.name}</h2>
          <p className="where">{shown.district} district</p>
          <p className="big">{rupees(shown.price)}</p>
          <p className="per">per quintal on {day(shown.date)}. {rupees(Math.round(shown.price / 100))} a kilo.</p>
          {live?.id === shown.id && <p className="live">Just reported: <b>{rupees(live.price)}</b> on {day(live.date)}</p>}
          {!fresh && <p className="alert">This is the newest price reported, and it is {shown.daysOld} days old.</p>}
          {shown.gapPct != null && shown.typical != null ? (
            <p className="gap">
              <b>{gapWords(shown.gapPct)}</b> the typical mandi price ({rupees(shown.typical)})
            </p>
          ) : (
            <p className="gap">Too few other mandis reported that day to compare.</p>
          )}
          <ForThisMandi mandi={shown} />
          <Share mandi={shown} />
        </div>
        <div className={`verdict ${shown.flag}`}>
          <h3>{shown.flag === 'weak' ? 'Price pattern' : `Pattern of the last ${snap.reportsPerBlock} prices`}</h3>
          <Badge flag={shown.flag} />
          {shown.score != null && <Meter score={shown.score} limit={snap.cutOff} label="Price pattern" />}
          <ul>{shown.reasons.map((r) => <li key={r}>{r.replace(/Rs /g, '₹')}</li>)}</ul>
          <p className="limits">A pattern to check, not proof. Weather or late reporting can look the same.</p>
        </div>
        <div className="wide">
          {series?.id === shown.id ? <Chart mandi={shown} series={series.data} /> : <div className="plot-wait">{failed ? 'The price history could not be loaded. Check your connection and reload.' : 'Loading price history'}</div>}
          {shown.past && shown.past.length > 0 && (
            <div className="past-list">
              <p>
                <b>Stood out before:</b>{' '}
                {shown.past.map((p) => `${day(p.from, false)} to ${day(p.to)}`).join('; ')}.
                {shown.past.some((p) => p.repeats >= 8) && ' Many of those prices were exact repeats, so old prices may have been sent again.'}
              </p>
            </div>
          )}
        </div>
      </section>

      <section className="better">
        <h2>Better prices within {REACH_KM} km</h2>
        {better.length ? (
          <>
            <ul>
              {better.map(({ mandi: m, km }) => (
                <li key={m.id}>
                  <a href={`#/mandi/${m.id}`}>{m.name}</a>
                  <span className="far">about {km} km away, {day(m.date, false)}</span>
                  <b>{rupees(m.price)}</b>
                  <span className="more">₹{(m.price - shown.price).toLocaleString('en-IN')} more</span>
                </li>
              ))}
            </ul>
            <p className="limits">Last {FRESH_DAYS} days, before transport. Straight-line distance.</p>
          </>
        ) : (
          <p>{shown.place ? `No mandi within ${REACH_KM} km reported a higher price in the last ${FRESH_DAYS} days.` : 'We could not place this mandi on the map, so we cannot list its neighbours.'}</p>
        )}
      </section>
    </main>
  )
}
