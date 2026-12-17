import { createContext, createElement, Fragment, use, type ReactNode } from 'react'
import en from './i18n/en.json'

export const LANGUAGES = { en: 'English', ta: 'தமிழ்', hi: 'हिन्दी', mr: 'मराठी', te: 'తెలుగు', kn: 'ಕನ್ನಡ', ml: 'മലയാളം' }
export type Lang = keyof typeof LANGUAGES
export type Key = keyof typeof en
export type Words = Partial<Record<Key, string>>

export type Wording = {
  lang: Lang
  setLang: (l: Lang) => void
  /** Plain text for a key, with {placeholders} filled in. English when a translation is missing. */
  t: (key: Key, vars?: Record<string, string | number>) => string
  /** The same, but placeholders may be elements, for example a large number inside a sentence. */
  rich: (key: Key, vars: Record<string, ReactNode>) => ReactNode
  day: (iso: string, withYear?: boolean) => string
}

export const WordingContext = createContext<Wording | null>(null)
export const useWords = () => use(WordingContext)!

export function wordingFor(lang: Lang, words: Words, setLang: (l: Lang) => void): Wording {
  // A missing sentence shows its key instead of breaking the page.
  const raw = (key: Key) => words[key] || en[key] || key
  return {
    lang,
    setLang,
    t: (key, vars = {}) => raw(key).replace(/\{(\w+)\}/g, (all, name: string) => String(vars[name] ?? all)),
    rich: (key, vars) => raw(key).split(/(\{\w+\})/).map((part, i) => createElement(Fragment, { key: i }, part.startsWith('{') ? vars[part.slice(1, -1)] : part)),
    // "nu-latn" keeps 0-9 digits in every language, so prices and dates look alike.
    day: (iso, withYear = true) => new Date(`${iso}T00:00:00`).toLocaleDateString(`${lang}-IN-u-nu-latn`, { day: 'numeric', month: 'short', ...(withYear && { year: 'numeric' }) }),
  }
}
