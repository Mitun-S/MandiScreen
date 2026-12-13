const LOW = -4
const HIGH = 6
const at = (v: number) => `${((Math.min(HIGH, Math.max(LOW, v)) - LOW) / (HIGH - LOW)) * 100}%`

/** How unusual a price pattern is. Past the limit line it gets flagged. */
export function Meter({ score, limit, label }: { score: number; limit: number; label: string }) {
  return (
    <div className="meter" role="img" aria-label={`${label}: score ${score}. The limit is ${limit}. ${score > limit ? 'Past the limit.' : 'Within the limit.'}`}>
      <div className="meter-bar">
        <i className="meter-over" style={{ left: at(limit) }} />
        <b className={score > limit ? 'over' : ''} style={{ left: at(score) }} />
      </div>
      <div className="meter-ends">
        <span>Usual</span>
        <span style={{ left: at(limit) }}>Limit</span>
        <span>Unusual</span>
      </div>
    </div>
  )
}
