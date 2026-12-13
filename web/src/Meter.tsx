import type { CSSProperties } from 'react'

type Props = {
  value: number
  /** Where the trouble starts, and where that point sits on the bar, in percent of its width. */
  limit: number
  limitAt?: number
  max?: number
  /** Colours the marker. Usually simply "past the limit". */
  over?: boolean
  name: string
  says?: string
  ends: [string, string]
}

/** How unusual something is. Scores crowd near the limit, so the stretch beyond it gets a fixed, readable share of the bar. */
export function Meter({ value, limit, limitAt = 79, max = 100, over = value >= limit, name, says, ends }: Props) {
  const v = Math.min(max, Math.max(0, value))
  const at = v <= limit ? (v / limit) * limitAt : limitAt + ((v - limit) / (max - limit)) * (98 - limitAt)
  return (
    <div className="meter" role="meter" aria-label={name} aria-valuemin={0} aria-valuemax={max} aria-valuenow={Math.round(v)} aria-valuetext={says}>
      <div className="meter-bar" style={{ '--limit': `${limitAt}%` } as CSSProperties}>
        <b className={over ? 'over' : undefined} style={{ left: `${at}%` }} />
      </div>
      <div className="meter-ends" aria-hidden="true">
        <span>{ends[0]}</span>
        <span>{ends[1]}</span>
      </div>
    </div>
  )
}
