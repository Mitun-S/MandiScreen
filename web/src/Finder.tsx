import { useId, useMemo, useRef, useState } from 'react'
import { Icon } from './Icon'
import { kmBetween, spotOf, storyMarket, type Index, type Market, type Role } from './data'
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

const open = (m: Market) => {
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

export function Finder({ index, current }: { index: Index; current: Market }) {
  const { t, lang } = useWords()
  const namesOf = useNames()
  const where = useWhere()
  const id = useId()
  const input = useRef<HTMLInputElement>(null)
  const [state, setState] = useState('')
  const [text, setText] = useState('')
  const [shown, setShown] = useState(false)
  const [active, setActive] = useState(0)
  const [note, setNote] = useState<'find.listening' | 'find.denied' | null>(null)

  // One row per place, even when it sells both big and small onions.
  const places = useMemo(() => {
    const first = new Map<string, Market>()
    for (const m of index.markets) if (!first.has(m.place) || m.onion === 'big') first.set(m.place, m)
    return [...first.values()].sort((a, b) => a.name.localeCompare(b.name))
  }, [index])

  const found = useMemo(() => {
    const want = text.trim().toLowerCase()
    const starts = (m: Market) => (m.name.toLowerCase().startsWith(want) || m.local?.startsWith(want) ? 0 : 1)
    return places
      .filter((m) => (!state || m.state === state) && (!want || [m.name, m.local, m.district, m.districtLocal].some((x) => x?.toLowerCase().includes(want))))
      .sort((a, b) => (want ? starts(a) - starts(b) : 0))
      .slice(0, 60)
  }, [places, state, text])

  const choose = (m: Market) => {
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
          {index.states.filter((s) => s.markets > 0).map((s) => <option key={s.id} value={s.id}>{t(`state.${s.id}` as Key)}</option>)}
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
                  <small>{where.full(m)}</small>
                </li>
              )
            })}
            {!found.length && <li className="hint">{t('find.none')}</li>}
          </ul>
        )}
        {note && <p className="note" role="status">{t(note)}</p>}
      </div>
    </div>
  )
}
