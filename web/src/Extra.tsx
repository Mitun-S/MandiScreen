import { useEffect, useState } from 'react'
import { Icon, type IconName } from './Icon'
import { FRESH_DAYS, kilo, verdictOf, type Market } from './data'
import { HELPLINE, REPORT_OFFICE, REPORT_URL } from './help'
import { useWords, type Key } from './i18n'
import { arrivalsKey, flagKey, rainKey, useGapText, useNames, useReasons, VERDICT } from './sentences'

/** Harmless explanations a fair reader should know before suspecting anyone. */
export function OtherReasons({ market: m }: { market: Market }) {
  const { t } = useWords()
  const old = m.flag === 'repeat' || m.flag === 'stale'
  const rows: { icon: IconName; text: string; warn?: boolean }[] = []
  if (m.rain14 != null) rows.push({ icon: 'rain', text: t(rainKey(m.rain14), { n: Math.round(m.rain14) }), warn: m.rain14 >= 100 })
  if (old) rows.push({ icon: 'repeat', text: t('check.fresh.bad'), warn: true })
  else if (m.flag !== 'weak' && m.daysOld <= FRESH_DAYS) rows.push({ icon: 'repeat', text: t('check.fresh.ok') })
  const onion = m.onion === 'big' || m.onion === 'small'
  const supply = arrivalsKey(m)
  const tonnes = (n = 0) => n.toLocaleString('en-IN', { maximumFractionDigits: 0 })
  // Arrivals are counted for onions only.
  if (onion) rows.push({ icon: 'boxes', text: t(supply, { n: tonnes(m.arrivals?.t), m: tonnes(m.arrivals?.usual) }), warn: supply === 'check.arrivals.high' || supply === 'check.arrivals.low' })
  return (
    <section>
      <h3>{t('check.title')}</h3>
      <ul className="rows">
        {rows.map((r) => <li key={r.icon} className={r.warn ? 'warn' : undefined}><Icon name={r.icon} />{r.text}</li>)}
      </ul>
    </section>
  )
}

/** The device's own voice for a language, if it has one. */
function useVoice(lang: string) {
  const [voice, setVoice] = useState<SpeechSynthesisVoice | null>(null)
  useEffect(() => {
    if (!('speechSynthesis' in window)) return
    const find = () => setVoice(speechSynthesis.getVoices().filter((v) => v.lang.startsWith(lang)).sort((a, b) => Number(b.lang.includes('IN')) - Number(a.lang.includes('IN')))[0] ?? null)
    find()
    speechSynthesis.addEventListener('voiceschanged', find)
    return () => {
      speechSynthesis.removeEventListener('voiceschanged', find)
      speechSynthesis.cancel()
    }
  }, [lang])
  return voice
}

export function Actions({ market: m }: { market: Market }) {
  const { t, day, lang } = useWords()
  const gap = useGapText()(m)
  const names = useNames()(m)
  const reasons = useReasons()(m)
  const voice = useVoice(lang)
  const [talking, setTalking] = useState(false)
  const office = REPORT_OFFICE[m.state]

  const onion = m.onion === 'big' || m.onion === 'small'
  const crop = onion ? '' : lang === 'en' ? t(`crop.${m.onion}` as Key).toLowerCase() : t(`crop.${m.onion}` as Key)
  const summary = t(onion ? 'share.text' : 'share.text.crop', { market: names.main, price: kilo(m.price), date: day(m.date), gap, crop })
  const speak = () => {
    speechSynthesis.cancel()
    if (talking) return setTalking(false)
    const talk = new SpeechSynthesisUtterance([summary, t(VERDICT[verdictOf(m)]), t(flagKey(m.kind, m.flag)), reasons[0]].filter(Boolean).join('. '))
    talk.voice = voice
    talk.lang = voice!.lang
    talk.onend = talk.onerror = () => setTalking(false)
    setTalking(true)
    speechSynthesis.speak(talk)
  }

  return (
    <section>
      <h3>{t('act.title')}</h3>
      <div className="buttons">
        <a className="button main" target="_blank" rel="noreferrer" href={`https://wa.me/?text=${encodeURIComponent(`${summary} ${location.origin}/#/market/${m.id}`)}`}><Icon name="share" />{t('act.whatsapp')}</a>
        {voice && <button className="button" onClick={speak}><Icon name={talking ? 'stop' : 'listen'} />{t(talking ? 'act.stop' : 'act.listen')}</button>}
        <button className="button" onClick={() => print()}><Icon name="print" />{t('act.print')}</button>
      </div>
      <ul className="rows">
        <li><Icon name="ask" />{t(m.kind === 'farmers' ? 'act.ask.board' : 'act.ask')}</li>
        <li><Icon name="call" /><div><a href={HELPLINE.dial}>{t('act.call', { phone: HELPLINE.phone })}</a><small>{t('act.call.hours')}</small></div></li>
        {m.kind === 'wholesale' && (
          <li>
            <Icon name="report" />
            <div>
              <a href={REPORT_URL} target="_blank" rel="noreferrer">{t('act.report')}</a>
              <small>{t('act.report.note')} {office && <a href={office.dial}>{office.city}: {office.phone}</a>}</small>
            </div>
          </li>
        )}
      </ul>
    </section>
  )
}
