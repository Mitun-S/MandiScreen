import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { NearestList } from './Gone'
import { Icon } from './Icon'
import { kmBetween, loadStopped, nearestLive, spotOf, storyMarket, type Crop, type Index, type Market, type Role, type Stopped } from './data'
import { useWords, type Key } from './i18n'
import { useNames, useWhere } from './sentences'

type Recognition = {
  lang: string
  start(): void
  onresult: (e: { results: { transcript: string }[][] }) => void
  onerror: () => void
  onend: () => void
}
const speech = window as { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition }
const Recognizer = speech.SpeechRecognition ?? speech.webkitSpeechRecognition

const open = (m: Market | Stopped) => {
  location.hash = `#/market/${m.id}`
}

export function RoleSwitch({ role, setRole }: { role: Role; setRole: (r: Role) => void }) {
  const { t } = useWords()
  return (
    <div className="switch" role="group">
      {(['sell', 'buy'] as const).map((r) => (
        <button key={r} aria-pressed={role === r} onClick={() => setRole(r)}>{t(`role.${r}`)}</button>
      ))}
    </div>
  )
}

export function Finder({ index, crop, current }: { index: Index; crop: Crop; current: Market | Stopped }) {
  const { t, lang, day } = useWords()
  const namesOf = useNames()
  const where = useWhere()
  const id = useId()
  const input = useRef<HTMLInputElement>(null)
  const [chosen, setState] = useState('')
  const [text, setText] = useState('')
  const [shown, setShown] = useState(false)
  const [active, setActive] = useState(0)
  const [note, setNote] = useState<'find.listening' | 'find.denied' | null>(null)

  // Markets that stopped reporting: fetched once someone searches or picks a state with none left, offered below the live ones.
  const [gone, setGone] = useState<Stopped[]>([])
  // Opening a market of another state (a link, a search, "nearest to me") lets go of the chosen state.
  const picked = index.states.find((s) => s.id === chosen && (s.markets === 0 || s.id === current.state))
  const state = picked?.id ?? ''
  const wantGone = !!text.trim() || picked?.markets === 0
  useEffect(() => {
    if (wantGone) loadStopped(crop).then(setGone, () => {})
  }, [wantGone, crop])

  // One row per place, even when it sells both big and small onions.
  const places = useMemo(() => {
    const first = new Map<string, Market>()
    for (const m of index.markets) if (!first.has(m.place) || m.onion === 'big') first.set(m.place, m)
    return [...first.values()].sort((a, b) => a.name.localeCompare(b.name))
  }, [index])

  const found = useMemo<(Market | Stopped)[]>(() => {
    const want = text.trim().toLowerCase()
    const starts = (m: Market | Stopped) => (m.name.toLowerCase().startsWith(want) || m.local?.startsWith(want) ? 0 : 1)
    const match = (m: Market | Stopped) => (!state || m.state === state) && (!want || [m.name, m.local, m.district, m.districtLocal].some((x) => x?.toLowerCase().includes(want)))
    const order = (a: Market | Stopped, b: Market | Stopped) => (want ? starts(a) - starts(b) : 0)
    return [...places.filter(match).sort(order), ...(want ? gone.filter(match).sort(order) : [])].slice(0, 60)
  }, [places, gone, state, text])

  // A state where nobody reports this crop any more: its nearest markets across the border.
  const across = useMemo(() => {
    const spots = picked?.markets === 0 ? gone.filter((m) => m.state === state).flatMap((m) => spotOf(m) ?? []) : []
    if (!spots.length) return []
    const mean = (k: 'lat' | 'lon') => spots.reduce((sum, s) => sum + s[k], 0) / spots.length
    return nearestLive({ lat: mean('lat'), lon: mean('lon') }, index.markets, crop === 'onion' ? 'big' : crop, 3)
  }, [picked, gone, state, index, crop])
  const word = lang === 'en' ? t(`crop.${crop}` as Key).toLowerCase() : t(`crop.${crop}` as Key)

  const choose = (m: Market | Stopped) => {
    open(m)
    setText('')
    setShown(false)
    input.current?.blur()
  }
  const pickState = (s: string) => {
    setState(s)
    const best = s && storyMarket(index, s)
    if (best) open(best)
  }
  const key = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      setShown(true)
      setActive((i) => Math.max(0, Math.min(found.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1))))
    } else if (e.key === 'Enter' && found[active]) choose(found[active])
    else if (e.key === 'Escape') setShown(false)
  }
  const search = (value: string) => {
    setText(value)
    setActive(0)
    setShown(true)
  }
  const nearest = () => {
    setNote(null)
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        const here = { lat: coords.latitude, lon: coords.longitude }
        const far = (m: Market) => {
          const spot = spotOf(m)
          return spot ? kmBetween(here, spot) : Infinity
        }
        choose(places.reduce((a, b) => (far(b) < far(a) ? b : a)))
      },
      () => setNote('find.denied'),
      { timeout: 10000, maximumAge: 600000 },
    )
  }
  const listen = () => {
    if (!Recognizer) return
    const ear = new Recognizer()
    ear.lang = `${lang}-IN`
    ear.onresult = (e) => {
      search(e.results[0][0].transcript.replace(/[.।]/g, ''))
      input.current?.focus()
    }
    ear.onerror = ear.onend = () => setNote(null)
    setNote('find.listening')
    ear.start()
  }

  return (
    <div className="finder">
      <div className="field state">
        <select aria-label={t('find.state')} value={state} onChange={(e) => pickState(e.target.value)}>
          <option value="">{t('find.all')}</option>
          {index.states.map((s) => <option key={s.id} value={s.id}>{t(`state.${s.id}` as Key)}</option>)}
        </select>
      </div>
      <div className="field market">
        <div className="box">
          <Icon name="search" />
          <input
            ref={input}
            role="combobox"
            aria-label={t('find.market')}
            aria-expanded={shown}
            aria-controls={`${id}-list`}
            aria-activedescendant={shown && found[active] ? `${id}-${found[active].id}` : undefined}
            autoComplete="off"
            placeholder={`${namesOf(current).main}, ${where.district(current)}`}
            value={text}
            onChange={(e) => search(e.target.value)}
            onFocus={() => setShown(true)}
            onBlur={() => setShown(false)}
            onKeyDown={key}
          />
          {Recognizer && <button type="button" onClick={listen} aria-label={t('find.speak')} title={t('find.speak')}><Icon name="mic" /></button>}
          {'geolocation' in navigator && <button type="button" onClick={nearest} className="near-me"><Icon name="near" /><span>{t('find.near')}</span></button>}
        </div>
        {shown && (
          <ul id={`${id}-list`} role="listbox" onPointerDown={(e) => e.preventDefault()}>
            {!text && <li className="hint">{t('find.type')}</li>}
            {found.map((m, i) => {
              const names = namesOf(m)
              return (
                <li key={m.id} id={`${id}-${m.id}`} role="option" aria-selected={i === active} onClick={() => choose(m)}>
                  <b>{names.main}</b> {names.other}
                  <small>{where.full(m)}{!('daysOld' in m) && ` · ${t('find.gone', { date: day(m.date) })}`}</small>
                </li>
              )
            })}
            {!found.length && <li className="hint">{t('find.none')}</li>}
          </ul>
        )}
        {note && <p className="note" role="status">{t(note)}</p>}
      </div>
      {picked && (picked.markets === 0 || picked.thin) && (
        <div className="state-note" role="status">
          <p>{picked.markets === 0 ? t('state.none.crop', { state: t(`state.${picked.id}` as Key), crop: word }) : crop === 'onion' ? t('state.thin', { n: picked.markets }) : t('state.thin.crop', { n: picked.markets, crop: word })}</p>
          {across.length > 0 && <NearestList found={across} />}
        </div>
      )}
    </div>
  )
}
