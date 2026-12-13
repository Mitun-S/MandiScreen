// The same rules as pipeline/names.py, for the live price lookup. tests/names.json checks both.

const WRAPPERS = /\(\s*uzhavar\s*sandhai\s*\)|\(?\s*rythu\s*bazar\s*\)?|,?\s*\brbz\b|\bapmc\b|\bagriculture produce market com+it+ee\b/gi

const SAME_PLACE: Record<string, Record<string, string>> = {
  MH: { ahmednagar: 'ahilyanagar', chandvad: 'chandwad', 'sangli-phale-bhajipura-market': 'sangli-phale-bhajipala-market' },
  KA: {
    bangalore: 'bengaluru',
    chikkamagalore: 'chikkamagaluru',
    'doddaballa-pur': 'doddaballapur',
    gowribidanoor: 'gauribidanur',
    'hubli-amaragol': 'hubballi',
    bijapur: 'vijayapura',
    kalburgi: 'kalaburagi',
    belgaum: 'belagavi',
    shimoga: 'shivamogga',
    hospet: 'hosapete',
    tumkur: 'tumakuru',
    mysore: 'mysuru',
  },
  TN: { udumalpet: 'udumalpettai', ulundurpettai: 'ulundurpet', thiruchengodu: 'tiruchengode', ajattihalli: 'a-jattihalli', vedasanthur: 'vedasandur' },
}

/** "Yeola", "Yeola APMC" and "APMC Yeola " are one market. Bracketed yard names stay: they are different yards. */
export function marketKey(name: string, state: string) {
  let text = name.replace(WRAPPERS, ' ')
  if (state === 'TN') text = text.replace(/\bRM\b/g, ' ')
  if (state === 'KL') text = text.trim().replace(/(\bmarket\b\s*)+$/i, '')
  const key = text.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '')
  return SAME_PLACE[state]?.[key] ?? key
}

/** Older spellings of a market that the feed may still use. */
export function otherSpellings(key: string, state: string) {
  return Object.entries(SAME_PLACE[state] ?? {}).flatMap(([old, now]) => (now === key ? [old.replace(/-/g, ' ')] : []))
}
