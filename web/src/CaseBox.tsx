import { useEffect, useState } from 'react'
import { Icon } from './Icon'
import type { Case } from './api-types'
import { load, type Market } from './data'
import { useWords, type Key } from './i18n'

/** A flagged market as a case for a person (pipeline/agent.py): the ordinary explanations first, then one next step. */
export function CaseBox({ market: m }: { market: Market }) {
  const { t } = useWords()
  const [file, setFile] = useState<Case[]>([])
  useEffect(() => {
    if (m.flag === 'look') load<{ cases: Case[] }>('/data/cases.json').then((x) => setFile(x.cases), () => {})
  }, [m.flag])
  const c = m.flag === 'look' ? file.find((x) => x.market === m.id && x.judged.to === m.block?.to) : undefined
  if (!c) return null
  const known = c.checks.filter((x) => x.found !== 'unknown')
  const missing = c.checks.length - known.length
  return (
    <section className="panel case">
      <h3>{t('case.title')}</h3>
      <p>{t('case.intro')}</p>
      <ul className="rows">
        {known.map((x) => <li key={x.id} className={x.found === 'explains' ? 'warn' : undefined}><Icon name={x.found === 'explains' ? 'look' : 'normal'} />{t(`case.${x.id}.${x.found}` as Key, { n: Math.round(x.n ?? 0) })}</li>)}
      </ul>
      {missing > 0 && <p className="soft">{t('case.unknown', { n: missing })}</p>}
      <p><b>{t(`case.next.${c.next}`)}</b></p>
    </section>
  )
}
