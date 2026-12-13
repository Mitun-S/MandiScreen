"""One market, many spellings. This file decides which names are the same place and what kind of market it is."""
import re

STATES = {"Tamil Nadu": "TN", "Kerala": "KL", "Keralam": "KL", "Karnataka": "KA", "Andhra Pradesh": "AP", "Telangana": "TS", "Maharashtra": "MH"}
STATE_NAMES = {"TN": "Tamil Nadu", "KL": "Kerala", "KA": "Karnataka", "AP": "Andhra Pradesh", "TS": "Telangana", "MH": "Maharashtra"}

FARMERS = re.compile(r"uzhavar\s*sandhai|rythu\s*bazar|\brbz\b", re.I)
WRAPPERS = re.compile(r"\(\s*uzhavar\s*sandhai\s*\)|\(?\s*rythu\s*bazar\s*\)?|,?\s*\brbz\b|\bapmc\b|\bagriculture produce market com+it+ee\b", re.I)

# Checked in the data: same state and district, and one name stops when the other starts.
SAME_PLACE = {
    "MH": {"ahmednagar": "ahilyanagar", "chandvad": "chandwad", "sangli-phale-bhajipura-market": "sangli-phale-bhajipala-market"},
    "KA": {"bangalore": "bengaluru", "chikkamagalore": "chikkamagaluru", "doddaballa-pur": "doddaballapur", "gowribidanoor": "gauribidanur",
           "hubli-amaragol": "hubballi", "bijapur": "vijayapura", "kalburgi": "kalaburagi", "belgaum": "belagavi", "shimoga": "shivamogga",
           "hospet": "hosapete", "tumkur": "tumakuru", "mysore": "mysuru"},
    "TN": {"udumalpet": "udumalpettai", "ulundurpettai": "ulundurpet", "thiruchengodu": "tiruchengode", "ajattihalli": "a-jattihalli", "vedasanthur": "vedasandur"},
}
# Spelling shown to people, where the feed's own spelling is out of date or garbled.
SHOW = {"KA": {"belagavi": "Belagavi", "shivamogga": "Shivamogga", "hosapete": "Hosapete", "bengaluru": "Bengaluru", "hubballi": "Hubballi"},
        "TS": {"mahboob-manison": "Mahboob Mansion (Malakpet)"}}
DISTRICTS = {
    "thirupathur": "Tirupathur", "tirupattur": "Tirupathur", "thirupur": "Tiruppur", "thiruppur": "Tiruppur", "chengalpet": "Chengalpattu",
    "nagercoil (kannyiakumari)": "Kanniyakumari", "kannyiakumari": "Kanniyakumari", "tuticorin": "Thoothukudi", "thiruvannamalai": "Tiruvannamalai",
    "thiruchirappalli": "Tiruchirappalli", "thirunelveli": "Tirunelveli", "thiruvellore": "Tiruvallur", "thiruvallur": "Tiruvallur", "thiruvarur": "Tiruvarur",
    "sivagangai": "Sivaganga", "kallakuruchi": "Kallakurichi", "villupuram": "Viluppuram", "the nilgiris": "Nilgiris",
    "ahmednagar": "Ahilyanagar", "amarawati": "Amravati", "chattrapati sambhajinagar": "Chhatrapati Sambhajinagar", "osmanabad": "Dharashiv",
    "jalana": "Jalna", "nasik": "Nashik", "bangalore": "Bengaluru", "belgaum": "Belagavi", "shimoga": "Shivamogga", "mysore": "Mysuru",
    "tumkur": "Tumakuru", "bijapur": "Vijayapura", "kalburgi": "Kalaburagi", "chikmagalur": "Chikkamagaluru", "bellary": "Ballari",
    "thenkasi": "Tenkasi", "palakad": "Palakkad", "kasargod": "Kasaragod", "ernakulum": "Ernakulam", "alleppey": "Alappuzha", "alappuzha": "Alappuzha", "trissur": "Thrissur", "calicut": "Kozhikode", "kozhikode(calicut)": "Kozhikode",
    "thirssur": "Thrissur", "thiruvananthapuram(trivandrum)": "Thiruvananthapuram", "cudapah": "YSR Kadapa", "cuddapah": "YSR Kadapa", "ysr": "YSR Kadapa",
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
    return SAME_PLACE.get(state, {}).get(key, key)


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
