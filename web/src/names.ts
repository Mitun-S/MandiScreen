// The same rules as pipeline/names.py, for the live price lookup. tests/names.json checks both.

const WRAPPERS = /\(\s*uzhavar\s*sandhai\s*\)|\(?\s*rythu\s*bazar\s*\)?|,?\s*\brbz\b|\bapmc\b|\bagriculture produce market com+it+ee\b/gi

const SAME_PLACE: Record<string, Record<string, string>> = {
  MH: {
    ahmednagar: 'ahilyanagar',
    chandvad: 'chandwad',
    'sangli-phale-bhajipura-market': 'sangli-phale-bhajipala-market',
    pimpalgaon: 'pimpalgaon-baswant',
    'vashi-new-mumbai': 'mumbai-onion-potato-market',
    'mumbai-onion-potato': 'mumbai-onion-potato-market',
    'laxmi-sopan-agriculture-produce-marketing-co-ltd': 'laxmi-sopan-agriculture-produce-marketing-co-ltd-barshi-dist-solapur',
    'malharshree-farmers-producer-co-ltd': 'malharshree-khajgi-krushi-utpann-bajar-chandanpuri-tal-malegaon-nashik',
    'om-chaitanya-multistate-agro-purpose-coop-society': 'omchatinya-multi-state-agro-purpose-co-op-society-dist-ahilyanagar',
    'shivsiddha-govind-producer-company-limited-sanchal': 'shivsiddha-govind-producer-company-ltd-sanchalit-khajgi-krushi-utpann-bajar-samati-abhona-kalwan',
    'shivsiddha-govind-producer-company-ltd-sanchalit-khajgi-krush-utpann-bajar-samati-nashik': 'shivsiddha-govind-producer-company-ltd-sanchalit-khajgi-krushi-utpann-bajar-samati-abhona-kalwan',
    'shree-rameshwar-krushi-market': 'shri-rameshwar-krushi-market-m-nagar-tal-deola-dist-nashik',
    'shree-rameshwar-krushi': 'shri-rameshwar-krushi-market-m-nagar-tal-deola-dist-nashik',
    'shree-sairaj-krushi': 'shree-sairaj-krushi-market-dist-ahilyanagar',
    'premium-krushi-utpanna-bazar': 'premium-krushi-utpanna-bazar-nashik',
    'janata-agri-market-dls-agro-infrastructure-pvt-lt': 'janata-agri-market-dls-agro-infrastructure-pvt-ltd-dist-dhule',
  },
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
    'mysore-bandipalya': 'mysuru',
    bagalakot: 'bagalkot',
    'bagalkot-bigali': 'bagalkot-bilagi',
    bhagepalli: 'bagepalli',
    'binny-mill-f-v-bangalore': 'binny-mill-ff-v-bengaluru',
    'binny-mill-f-v-bengaluru': 'binny-mill-ff-v-bengaluru',
    'chamaraj-nagar': 'chamarajanagar',
    channapatana: 'channapatna',
    mulabagilu: 'mulbagal',
    mangalore: 'mangaluru',
  },
  TN: {
    udumalpet: 'udumalpettai',
    ulundurpettai: 'ulundurpet',
    thiruchengodu: 'tiruchengode',
    ajattihalli: 'a-jattihalli',
    vedasanthur: 'vedasandur',
    'ariyalur-market': 'ariyalur',
    arur: 'harur',
    attur: 'athur',
    bodinayakkanur: 'bodinayakanur',
    chengalpattu: 'chengalpet',
    cumbum: 'kambam',
    dharampuri: 'dharmapuri',
    edappadi: 'edapadi',
    jayamkondam: 'jeyankondam',
    kanchipuram: 'kancheepuram',
    kangeyam: 'kangayam',
    'katpadi-uzhavar-santhai': 'katpadi',
    mailaduthurai: 'mayiladuthurai',
    mannargudi: 'mannargudi-i',
    mannarkudi: 'mannargudi-ii',
    palakode: 'palacode',
    'polur-thiruvannamalai': 'polur',
    'ramanathapuram-phase-3': 'ramanathapuram',
    sangarapuram: 'sankarapuram',
    sankarankovil: 'sankarankoil',
    sathyamangalam: 'sathiyamagalam',
    singampuneri: 'singampunari',
    thammampati: 'thammampatti',
    thenkasi: 'tenkasi',
    thiruvannamalai: 'tiruvannamalai',
    thiruvarur: 'tiruvarur',
    thoothukudi: 'tuticorin',
    usilampatty: 'usilampatti',
    vaniyambadi: 'vaniyampadi',
  },
  KL: {
    manathavady: 'mananthavady',
    kodumgalloor: 'kodungalloor',
  },
  TS: {
    'excise-colony-under-warangal': 'excise-colony',
    ibrahimputnam: 'ibrahimpatnam',
    mehndipatnam: 'mehdipatnam',
    mahbubnagar: 'mahabubnagar',
    miryalaguda: 'miryalguda',
    falaknama: 'falaknuma',
  },
  AP: {
    vayalapadu: 'valmikipuram',
    chittoor: 'chittor',
  },
}

/** Towns with a wholesale yard and a farmers' market whose prices are far apart: the farmers' market has a key of its own. */
const TWO_YARDS: Record<string, string[]> = { TS: ['karimnagar'], AP: ['kurnool'] }

/** Links shared before a market was renamed: 'tomato-tn-arur' is now 'tomato-tn-harur'. Anything else comes back unchanged. */
export function currentId(id: string) {
  const [, crop = '', state, key, small = ''] = /^((?:tomato|potato|carrot)-)?([a-z]{2})-(.+?)(-small)?$/.exec(id) ?? []
  const now = state && SAME_PLACE[state.toUpperCase()]?.[key]
  return now ? `${crop}${state}-${now}${small}` : id
}

/** "Yeola", "Yeola APMC" and "APMC Yeola " are one market. Bracketed yard names stay: they are different yards. */
export function marketKey(name: string, state: string) {
  let text = name.replace(WRAPPERS, ' ')
  if (state === 'TN') text = text.replace(/\bRM\b/g, ' ')
  if (state === 'KL') text = text.trim().replace(/(\bmarket\b\s*)+$/i, '')
  const key = text.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '')
  const now = SAME_PLACE[state]?.[key] ?? key
  return TWO_YARDS[state]?.includes(now) && /rythu\s*bazar|\brbz\b/i.test(name) ? `${now}-rythu-bazar` : now
}

/** Older spellings of a market that the feed may still use. */
export function otherSpellings(key: string, state: string) {
  return Object.entries(SAME_PLACE[state] ?? {}).flatMap(([old, now]) => (now === key ? [old.replace(/-/g, ' ')] : []))
}
