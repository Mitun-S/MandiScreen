/** A small chart of this market against nearby markets, with no axes. It stretches to fill its box. */
export function Lines({ price, near, before, label }: { price: number[]; near: (number | null)[]; before?: number[]; label: string }) {
  const all = [...price, ...(before ?? []), ...near.filter((v) => v != null)]
  const low = Math.min(...all)
  const size = Math.max(...all) - low || 1
  const line = (values: (number | null)[]) => {
    let pen = 'M'
    return values
      .map((v, i) => {
        if (v == null) {
          pen = 'M'
          return ''
        }
        const step = `${pen}${((i / (values.length - 1)) * 200).toFixed(1)} ${(74 - ((v - low) / size) * 68).toFixed(1)}`
        pen = 'L'
        return step
      })
      .join('')
  }
  return (
    <svg className="lines" viewBox="0 0 200 80" preserveAspectRatio="none" role="img" aria-label={label}>
      {before && <path className="line before" d={line(before)} />}
      <path className="line near" d={line(near)} />
      <path className="line this" d={line(price)} />
    </svg>
  )
}
