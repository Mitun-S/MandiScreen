"""One market, many spellings. This file decides which names are the same place and what kind of market it is."""
import re

STATES = {"Tamil Nadu": "TN", "Kerala": "KL", "Keralam": "KL", "Karnataka": "KA", "Andhra Pradesh": "AP", "Telangana": "TS", "Maharashtra": "MH"}
STATE_NAMES = {"TN": "Tamil Nadu", "KL": "Kerala", "KA": "Karnataka", "AP": "Andhra Pradesh", "TS": "Telangana", "MH": "Maharashtra"}

FARMERS = re.compile(r"uzhavar\s*sandhai|rythu\s*bazar|\brbz\b", re.I)
WRAPPERS = re.compile(r"\(\s*uzhavar\s*sandhai\s*\)|\(?\s*rythu\s*bazar\s*\)?|,?\s*\brbz\b|\bapmc\b|\bagriculture produce market com+it+ee\b", re.I)

# Checked in the data (pipeline/rename_audit.py): same state, and one name stops when the other starts, or both names carried the
# same prices while the feed used both. The right-hand side is the name the feed uses now. web/src/names.ts holds the same list.
SAME_PLACE = {
    "MH": {
        "ahmednagar": "ahilyanagar", "chandvad": "chandwad", "sangli-phale-bhajipura-market": "sangli-phale-bhajipala-market",
        "pimpalgaon": "pimpalgaon-baswant", "vashi-new-mumbai": "mumbai-onion-potato-market", "mumbai-onion-potato": "mumbai-onion-potato-market",
        "laxmi-sopan-agriculture-produce-marketing-co-ltd": "laxmi-sopan-agriculture-produce-marketing-co-ltd-barshi-dist-solapur",
        "malharshree-farmers-producer-co-ltd": "malharshree-khajgi-krushi-utpann-bajar-chandanpuri-tal-malegaon-nashik",
        "om-chaitanya-multistate-agro-purpose-coop-society": "omchatinya-multi-state-agro-purpose-co-op-society-dist-ahilyanagar",
        "shivsiddha-govind-producer-company-limited-sanchal": "shivsiddha-govind-producer-company-ltd-sanchalit-khajgi-krushi-utpann-bajar-samati-abhona-kalwan",
        "shivsiddha-govind-producer-company-ltd-sanchalit-khajgi-krush-utpann-bajar-samati-nashik": "shivsiddha-govind-producer-company-ltd-sanchalit-khajgi-krushi-utpann-bajar-samati-abhona-kalwan",
        "shree-rameshwar-krushi-market": "shri-rameshwar-krushi-market-m-nagar-tal-deola-dist-nashik", "shree-rameshwar-krushi": "shri-rameshwar-krushi-market-m-nagar-tal-deola-dist-nashik",
        "shree-sairaj-krushi": "shree-sairaj-krushi-market-dist-ahilyanagar", "premium-krushi-utpanna-bazar": "premium-krushi-utpanna-bazar-nashik",
        "janata-agri-market-dls-agro-infrastructure-pvt-lt": "janata-agri-market-dls-agro-infrastructure-pvt-ltd-dist-dhule",
    },
    "KA": {
        "bangalore": "bengaluru", "chikkamagalore": "chikkamagaluru", "doddaballa-pur": "doddaballapur", "gowribidanoor": "gauribidanur",
        "hubli-amaragol": "hubballi", "bijapur": "vijayapura", "kalburgi": "kalaburagi", "belgaum": "belagavi", "shimoga": "shivamogga",
        "hospet": "hosapete", "tumkur": "tumakuru", "mysore": "mysuru", "mysore-bandipalya": "mysuru", "bagalakot": "bagalkot", "bagalkot-bigali": "bagalkot-bilagi",
        "bhagepalli": "bagepalli", "binny-mill-f-v-bangalore": "binny-mill-ff-v-bengaluru", "binny-mill-f-v-bengaluru": "binny-mill-ff-v-bengaluru",
        "chamaraj-nagar": "chamarajanagar", "channapatana": "channapatna", "mulabagilu": "mulbagal", "mangalore": "mangaluru",
    },
    "TN": {
        "udumalpet": "udumalpettai", "ulundurpettai": "ulundurpet", "thiruchengodu": "tiruchengode", "ajattihalli": "a-jattihalli", "vedasanthur": "vedasandur",
        "ariyalur-market": "ariyalur", "arur": "harur", "attur": "athur", "bodinayakkanur": "bodinayakanur", "chengalpattu": "chengalpet", "cumbum": "kambam",
        "dharampuri": "dharmapuri", "edappadi": "edapadi", "jayamkondam": "jeyankondam", "kanchipuram": "kancheepuram", "kangeyam": "kangayam",
        "katpadi-uzhavar-santhai": "katpadi", "mailaduthurai": "mayiladuthurai", "mannargudi": "mannargudi-i", "mannarkudi": "mannargudi-ii", "palakode": "palacode",
        "polur-thiruvannamalai": "polur", "ramanathapuram-phase-3": "ramanathapuram", "sangarapuram": "sankarapuram", "sankarankovil": "sankarankoil",
        "sathyamangalam": "sathiyamagalam", "singampuneri": "singampunari", "thammampati": "thammampatti", "thenkasi": "tenkasi", "thiruvannamalai": "tiruvannamalai",
        "thiruvarur": "tiruvarur", "thoothukudi": "tuticorin", "usilampatty": "usilampatti", "vaniyambadi": "vaniyampadi",
    },
    "KL": {"manathavady": "mananthavady", "kodumgalloor": "kodungalloor"},
    "TS": {"excise-colony-under-warangal": "excise-colony", "ibrahimputnam": "ibrahimpatnam", "mehndipatnam": "mehdipatnam", "mahbubnagar": "mahabubnagar",
           "miryalaguda": "miryalguda", "falaknama": "falaknuma"},
    "AP": {"vayalapadu": "valmikipuram", "chittoor": "chittor"},
}
# Towns with a wholesale yard AND a farmers' market (Rythu Bazar) whose prices are two to three times apart. The plain key is the
# wholesale yard; the farmers' market gets its own. Elsewhere only one of the two still reports, and it has the plain key.
TWO_YARDS = {"TS": {"karimnagar"}, "AP": {"kurnool"}}
RYTHU = "-rythu-bazar"
# Spelling shown to people, where the feed's own spelling is out of date or garbled.
SHOW = {"KA": {"belagavi": "Belagavi", "shivamogga": "Shivamogga", "hosapete": "Hosapete", "bengaluru": "Bengaluru", "hubballi": "Hubballi"},
        "TS": {"mahboob-manison": "Mahboob Mansion (Malakpet)"},
        "TN": {"tuticorin": "Thoothukudi", "chengalpet": "Chengalpattu", "edapadi": "Edappadi", "sathiyamagalam": "Sathyamangalam", "athur": "Attur (Salem)"},
        "AP": {"chittor": "Chittoor"}}
DISTRICTS = {
    "thirupathur": "Tirupathur", "tirupattur": "Tirupathur", "thirupur": "Tiruppur", "thiruppur": "Tiruppur", "chengalpet": "Chengalpattu",
    "nagercoil (kannyiakumari)": "Kanniyakumari", "kannyiakumari": "Kanniyakumari", "tuticorin": "Thoothukudi", "thiruvannamalai": "Tiruvannamalai",
    "thiruchirappalli": "Tiruchirappalli", "thirunelveli": "Tirunelveli", "thiruvellore": "Tiruvallur", "thiruvallur": "Tiruvallur", "thiruvarur": "Tiruvarur",
    "sivagangai": "Sivaganga", "kallakuruchi": "Kallakurichi", "villupuram": "Viluppuram", "the nilgiris": "Nilgiris",
    "ahmednagar": "Ahilyanagar", "amarawati": "Amravati", "chattrapati sambhajinagar": "Chhatrapati Sambhajinagar", "osmanabad": "Dharashiv",
    "jalana": "Jalna", "nasik": "Nashik", "bangalore": "Bengaluru", "belgaum": "Belagavi", "shimoga": "Shivamogga", "mysore": "Mysuru",
    "tumkur": "Tumakuru", "bijapur": "Vijayapura", "kalburgi": "Kalaburagi", "chikmagalur": "Chikkamagaluru", "bellary": "Ballari",
    "thenkasi": "Tenkasi", "palakad": "Palakkad", "kasargod": "Kasaragod", "ernakulum": "Ernakulam", "alleppey": "Alappuzha", "alappuzha": "Alappuzha", "trissur": "Thrissur", "calicut": "Kozhikode", "kozhikode(calicut)": "Kozhikode",
    "thirssur": "Thrissur", "thiruvananthapuram(trivandrum)": "Thiruvananthapuram", "chittor": "Chittoor", "cudapah": "YSR Kadapa", "cuddapah": "YSR Kadapa", "ysr": "YSR Kadapa",
}


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def plain_name(name, state):
    """"Yeola", "Yeola APMC" and "APMC Yeola " become "Yeola". Bracketed yard names stay: they are different yards."""
    text = WRAPPERS.sub(" ", str(name))
    if state == "TN":
        text = re.sub(r"\bRM\b", " ", text)
    if state == "KL":
        text = re.sub(r"(\bmarket\b\s*)+$", "", text.strip(), flags=re.I)
    text = re.sub(r"\s+", " ", text).strip(" ,-")
    text = re.sub(r"\s*\(\s*(.*?)\s*\)", r" (\1)", text).strip()
    return text.title() if text.isupper() else text


def market_key(name, state):
    key = slug(plain_name(name, state))
    key = SAME_PLACE.get(state, {}).get(key, key)
    return key + RYTHU if key in TWO_YARDS.get(state, ()) and FARMERS.search(str(name)) else key


def rejoin(places):
    """Apply SAME_PLACE to keys made earlier ('tn-arur' becomes 'tn-harur'), so a new join also reaches data already on disk."""
    now = {f"{st.lower()}-{old}": f"{st.lower()}-{new}" for st, pairs in SAME_PLACE.items() for old, new in pairs.items()}
    return places.map(lambda p: now.get(p, p))


def show_name(name, state):
    return SHOW.get(state, {}).get(market_key(name, state)) or plain_name(name, state)


def kind_label(name, state):
    """(kind, label). In Tamil Nadu the regulated markets report the same consumer-level board prices as the Uzhavar Sandhais."""
    if state == "TN":
        return "farmers", "Uzhavar Sandhai" if FARMERS.search(name) else "Regulated market"
    if FARMERS.search(name):
        return "farmers", "Rythu Bazar"
    return "wholesale", None


def district_name(name):
    text = re.sub(r"\s+", " ", str(name)).strip()
    return DISTRICTS.get(text.lower(), text.title() if text.isupper() or text.islower() else text)
