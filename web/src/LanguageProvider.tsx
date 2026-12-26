import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { loadFont } from './fonts'
import { LANGUAGES, wordingFor, WordingContext, type Lang, type Words } from './i18n'

const files = import.meta.glob<Words>(['./i18n/*.json', '!./i18n/en.json'], { import: 'default' })

function firstLanguage(): Lang {
  const known = (x: string | null | undefined): x is Lang => !!x && x in LANGUAGES
  try {
    const saved = localStorage.getItem('lang')
    if (known(saved)) return saved
  } catch {
    // Private browsing can block storage. The browser's own language is a good guess.
  }
  return navigator.languages.map((l) => l.slice(0, 2)).find(known) ?? 'en'
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [lang, setLang] = useState(firstLanguage)
  const [loaded, setLoaded] = useState<{ lang: Lang; words: Words } | null>(null)
  // English until the chosen language has arrived.
  const words = loaded?.lang === lang ? loaded.words : null
  const shown = words ? lang : 'en'

  useEffect(() => {
    let on = true
    if (lang !== 'en') files[`./i18n/${lang}.json`]?.().then((words) => on && setLoaded({ lang, words }), () => {})
    return () => {
      on = false
    }
  }, [lang])

  useEffect(() => {
    document.documentElement.lang = shown
    loadFont(shown)
  }, [shown])

  const value = useMemo(() => {
    const choose = (l: Lang) => {
      try {
        localStorage.setItem('lang', l)
      } catch {
        // The choice still holds until the page is closed.
      }
      setLang(l)
    }
    return { ...wordingFor(shown, words ?? {}, choose), lang }
  }, [lang, shown, words])

  return <WordingContext value={value}>{children}</WordingContext>
}
