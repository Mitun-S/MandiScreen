import type { Lang } from './i18n'

// The lettering of each Indian script, 50 to 260 KB. Phones already have letters for all of them, so these are fetched only for the language someone reads in.
const FONTS: Partial<Record<Lang, () => Promise<unknown>>> = {
  ta: () => import('@fontsource-variable/anek-tamil'),
  hi: () => import('@fontsource-variable/anek-devanagari'),
  mr: () => import('@fontsource-variable/anek-devanagari'),
  te: () => import('@fontsource-variable/anek-telugu'),
  kn: () => import('@fontsource-variable/anek-kannada'),
  ml: () => import('@fontsource-variable/anek-malayalam'),
}

/** Not on a slow connection or with data saving on: there the phone's own letters do, and the prices come first. */
export function loadFont(lang: Lang) {
  const line = (navigator as { connection?: { saveData?: boolean; effectiveType?: string } }).connection
  if (!line?.saveData && !line?.effectiveType?.includes('2g')) FONTS[lang]?.().catch(() => {})
}
