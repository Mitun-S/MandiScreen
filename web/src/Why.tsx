import type { Index, Market } from './data'
import { useWords, type Key } from './i18n'

const STALE_REPORTS = 4 // pipeline/boards.py, SAME
const GUARD: Record<NonNullable<Market['guards']>[number], Key> = { above_peers: 'clue.above', thin_state: 'clue.thin', variety_mismatch: 'clue.variety' }

/** The numbers behind the second answer. Wholesale: the last 25 prices against this market's own past. Farmers' market: against the limits of the board rule. */
export function Why({ market: m, index }: { market: Market; index: Index }) {
  const { t } = useWords()
  const signed = (v: number) => {
    const n = Math.round(Math.abs(v))
    return `${n === 0 ? '' : v > 0 ? '+' : '−'}${n}%`
  }
  const board = m.kind === 'farmers'
  const c = m.clues
  const rows: [Key, string, string][] = c
    ? [
        ['clue.gap', `${c.gap[0]}%`, `${c.gap[1]}%`],
        ['clue.moves', String(Math.round(c.moves[0])), String(Math.round(c.moves[1]))],
        ['clue.same', t('clue.of', { n: Math.round(c.same[0]), m: 24 }), t('clue.of', { n: Math.round(c.same[1]), m: 24 })],
        ['clue.level', signed(c.level[0]), signed(c.level[1])],
      ]
    : board && m.flag !== 'weak'
      ? [
          ['clue.run', String(m.sameFor ?? 1), String(STALE_REPORTS)],
          ['clue.drift', m.drift == null ? '–' : signed(m.drift), `${index.boardLimit}%`],
        ]
      : []
  if (!rows.length) return null
  const notes: Key[] = [...(m.borderline ? (['clue.border'] as const) : []), // A repeated price keeps its own label, so there is nothing to explain away.
    ...(m.flag === 'normal' ? (m.guards ?? []).map((g) => GUARD[g]) : [])]
  return (
    <section className="panel why">
      <h3>{t('clue.title')}</h3>
      <table>
        <thead><tr><th><span className="sr">{t('clue.sign')}</span></th><th className="num">{t(board ? 'clue.now' : 'chart.judged')}</th><th className="num">{t(board ? 'clue.limit' : 'clue.usual')}</th></tr></thead>
        <tbody>{rows.map(([label, now, other]) => <tr key={label}><th scope="row">{t(label)}</th><td className="num"><b>{now}</b></td><td className="num">{other}</td></tr>)}</tbody>
      </table>
      {notes.map((k) => <p key={k}><b>{t(k)}</b></p>)}
      <p className="soft">{t(board ? 'clue.board' : 'clue.ai')}{m.nearCount && m.nearKm != null ? ` ${t('clue.near', { n: m.nearCount, km: Math.round(m.nearKm) })}` : ''}</p>
    </section>
  )
}
