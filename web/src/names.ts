// Same rule as pipeline/clean.py. tests/names.json checks both.
const SAME_PLACE: Record<string, string> = {
  ahmednagar: 'ahilyanagar',
  chandvad: 'chandwad',
  'sangli-phale-bhajipura-market': 'sangli-phale-bhajipala-market',
}

/** "Yeola", "Yeola APMC" and "APMC Yeola " are one mandi. Bracketed parts are different yards, so they stay. */
export function mandiId(name: string) {
  const key = name
    .replace(/\bAPMC\b|\bagriculture produce market com+it+ee\b/gi, ' ')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
  return SAME_PLACE[key] ?? key
}
