import { FLAG_TEXT, type Flag } from './data'

const ICON: Record<Flag, string> = {
  look: 'M8 1.5 15 14H1L8 1.5Zm0 4.500v4m0 1.700v.1',
  normal: 'M2.500 8.500l3.700 3.700L13.500 4.500',
  weak: 'M5.500 6a2.500 2.500 0 1 1 3.600 2.200c-.8.400-1.100.9-1.100 1.800m0 2.500v.1',
}

export function Badge({ flag }: { flag: Flag }) {
  return (
    <span className={`badge ${flag}`}>
      <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d={ICON[flag]} /></svg>
      {FLAG_TEXT[flag]}
    </span>
  )
}
