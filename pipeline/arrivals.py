"""Official daily onion arrivals, from the three states that publish them openly (no login, no CAPTCHA).

  Karnataka    Krishi Marata Vahini, "Date Wise Report"                          any month
  Telangana    Department of Agricultural Marketing, "Arrivals & Prices"         any dates
  Maharashtra  MSAMB price information page                                      the last 8 days only

Two uses: a big or small supply is an innocent reason for a low or high price, and these sites give a second official
source to check our prices against. We found no open daily arrivals for Tamil Nadu, Kerala or Andhra Pradesh.

    python pipeline/arrivals.py           # download what is missing, then build data/arrivals/arrivals.csv
    python pipeline/arrivals.py --fresh   # ask again for the last two months and Maharashtra's week (the daily refresh)

arrivals.csv keeps every day it ever held, because Maharashtra shows only the last week. A site that does not answer leaves
its old page in place: arrivals only explain a price, so their absence never stops a refresh.
"""
import datetime as dt
import html
import re
import sys
import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "arrivals" / "raw"
OUT = ROOT / "data" / "arrivals" / "arrivals.csv"
AGENT = {"User-Agent": "price-data-fetch/1.0"}
KA_URL = "https://krama.karnataka.gov.in/Reports/DateWiseReport"
TS_URL = "http://183.82.5.184/tgmarketing/DailyArrivalsnPricesBetweenDates.aspx"
MH_URL = "https://www.msamb.com/ApmcDetail/DataGridBind?commodityCode=08035&apmcCode=null"
KEEP_MONTHS = 3


def hidden(page):
    """Every hidden form field, which these sites need back."""
    out = {}
    for tag in re.findall(r"<input[^>]+type=[\"']hidden[\"'][^>]*>", page, re.I):
        name = re.search(r"name=[\"']([^\"']+)", tag)
        value = re.search(r"value=[\"']([^\"']*)", tag)
        if name:
            out[name.group(1)] = html.unescape(value.group(1)) if value else ""
    return out


def table_rows(page):
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S | re.I):
        yield [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S | re.I)]


def last_months(now, count=KEEP_MONTHS):
    return [((now.year * 12 + now.month - 1 - i) // 12, (now.year * 12 + now.month - 1 - i) % 12 + 1) for i in reversed(range(count))]


def save(path, get, looks_right):
    """Replace the saved page only with a real answer."""
    try:
        text = get()
    except requests.RequestException as problem:
        print(f"  {path.name}: no answer ({type(problem).__name__}), the saved page stays", flush=True)
        return
    if looks_right(text):
        path.write_text(text, encoding="utf-8")
    else:
        print(f"  {path.name}: the answer has no price table, the saved page stays", flush=True)
    time.sleep(3)


def download(fresh=False, now=None):
    now = now or dt.date.today()
    RAW.mkdir(parents=True, exist_ok=True)
    web = requests.Session()
    web.headers.update(AGENT)
    has_days = lambda text: bool(re.search(r"\d{2}[/-]\d{2}[/-]\d{4}\s*<", text)) and len(text) > 5000  # noqa: E731
    months = last_months(now)
    for year, month in months:
        again = fresh and (year, month) in months[-2:]

        def karnataka(year=year, month=month):
            form = hidden(web.get(KA_URL, timeout=(15, 60)).text)
            form.update({"_ctl0:MainContent:ddlmonth": str(month), "_ctl0:MainContent:ddlyear": str(year), "_ctl0:MainContent:ddlcommodity": "23",
                         "_ctl0:MainContent:ddlmarket": "AllMarkets", "_ctl0:MainContent:viewreport": "View Report"})
            return web.post(KA_URL, data=form, timeout=(15, 90)).text

        def telangana(year=year, month=month):
            last = min(pd.Period(f"{year}-{month:02}").end_time.date(), now)
            form = hidden(web.get(TS_URL, timeout=(15, 60)).text)
            box = "ctl00$ContentPlaceHolder1$"
            form.update({"__EVENTTARGET": "", "__EVENTARGUMENT": "", box + "txtDate1": f"01-{month:02}-{year}", box + "txtDate2": last.strftime("%d-%m-%Y"),
                         box + "ddlCommodity": "55", box + "btnShow": "Show"})
            return web.post(TS_URL, data=form, timeout=(15, 90)).text

        for state, get in (("ka", karnataka), ("ts", telangana)):
            path = RAW / f"{state}-{year}-{month:02}.html"
            if again or not path.exists():
                save(path, get, has_days)
    path = RAW / "mh-latest.html"
    if fresh or not path.exists():
        save(path, lambda: web.get(MH_URL, timeout=(15, 60), headers={"X-Requested-With": "XMLHttpRequest", "Referer": "https://www.msamb.com/ApmcDetail/APMCPriceInformation"}).text, has_days)


def number(text):
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return None


def parse():
    rows = []
    for path in sorted(RAW.glob("ka-*.html")):
        market = ""
        for c in table_rows(path.read_text(encoding="utf-8")):
            date = next((i for i, x in enumerate(c) if re.fullmatch(r"\d{2}/\d{2}/\d{4}", x)), None)
            if date is None or any(x.lower().startswith("total") for x in c[:2]):
                continue
            if date > 0 and c[date - 1]:
                market = c[date - 1]
            v = [number(x) for x in c[date + 1:]]
            nums = [x for x in v if x is not None]
            if len(nums) >= 4:
                rows.append(("KA", market, c[date], c[date + 1], nums[0] / 10, nums[-3], nums[-2], nums[-1]))
    for path in sorted(RAW.glob("ts-*.html")):
        variety = ""
        for c in table_rows(path.read_text(encoding="utf-8")):
            date = next((i for i, x in enumerate(c) if re.fullmatch(r"\d{2}-\d{2}-\d{4}", x)), None)
            if date is None or date < 1:
                continue
            if date > 1 and c[date - 2]:
                variety = c[date - 2]
            nums = [number(x) for x in c[date + 1:date + 5]]
            if len(nums) == 4 and None not in nums:
                rows.append(("TS", c[date - 1], c[date].replace("-", "/"), variety, nums[0] / 10, nums[2], nums[1], nums[3]))
    date = ""
    for c in table_rows((RAW / "mh-latest.html").read_text(encoding="utf-8")):
        if len(c) == 1 and re.fullmatch(r"\d{2}/\d{2}/\d{4}", c[0]):
            date = c[0]
        elif len(c) == 7 and date and number(c[3]) is not None:
            rows.append(("MH", c[0], date, c[1], number(c[3]) / 10, number(c[4]), number(c[5]), number(c[6])))
    t = pd.DataFrame(rows, columns=["state", "market", "date", "variety", "tonnes", "low", "high", "modal"])
    t["date"] = pd.to_datetime(t.date, format="%d/%m/%Y")
    return t


def keep_old_days(held, new):
    """Add the market-days the sites no longer show. A market-day in both comes from the new page, whole."""
    seen = set(zip(new.state, new.market, new.date))
    gone = [key not in seen for key in zip(held.state, held.market, held.date)]
    return pd.concat([held[gone], new], ignore_index=True)


def match(t, ours):
    """Which of our markets each official market is. The state sites spell names their own way, or in Marathi, so markets are
    matched by their price reports: the same lowest, highest and usual price on the same days."""
    keys = ["state", "date", "low", "high", "modal"]
    hits = t.merge(ours[[*keys, "key"]].drop_duplicates(), on=keys).groupby(["state", "market", "key"]).date.nunique().rename("days").reset_index()
    hits = hits.sort_values("days", ascending=False)
    hits["share"] = hits.days / hits.groupby(["state", "market"]).days.transform("sum")
    hits = hits[(hits.days >= 2) & (hits.share >= 0.5)]
    return hits.drop_duplicates(["state", "market"]).drop_duplicates(["state", "key"])


def summarise(t):
    import clean
    ours = clean.load()
    pairs = match(t, ours)
    t = t.merge(pairs[["state", "market", "key"]], on=["state", "market"])

    # Accuracy: on days when both sources have a report, do they give the same price?
    our_prices = ours.groupby(["state", "key", "date"]).modal.agg(list)
    both = [(r.state, min(abs(x / r.modal - 1) for x in our_prices[(r.state, r.key, r.date)]) <= 0.01)
            for r in t.itertuples() if r.modal > 0 and (r.state, r.key, r.date) in our_prices.index]
    check = pd.DataFrame(both, columns=["state", "same"])

    # What is usual for this market in this month, from ten years of arrivals.
    import json
    old = pd.read_csv(ROOT / "data/history/onion_2014_2024.csv.gz", parse_dates=["date"])
    places = json.loads((ROOT / "data/history/markets.json").read_text(encoding="utf-8"))
    old["place"] = old.id.map(lambda i: places[i]["place"])
    newest = t.date.max()
    month = old[(old.date.dt.month == newest.month) & (old.arrivals > 0.1)].groupby("place").arrivals.agg(["median", "size"])
    days = t.assign(place=t.state.str.lower() + "-" + t.key).groupby(["place", "date"]).tonnes.sum().reset_index()
    out = {}
    for place, g in days.groupby("place"):
        last = g.sort_values("date").iloc[-1]
        if (newest - last.date).days > 7 or last.tonnes <= 0:
            continue
        out[place] = {"t": round(float(last.tonnes), 1 if last.tonnes < 10 else 0), "date": str(last.date.date())}
        if place in month.index and month.loc[place, "size"] >= 30:
            usual = float(month.loc[place, "median"])
            out[place]["usual"] = round(usual, 1 if usual < 10 else 0)
    result = {"markets": out, "crossCheck": {"compared": len(check), "same": round(float(check.same.mean()), 4), "markets": len(pairs),
                                             "byState": {k: {"compared": int(len(g)), "same": round(float(g.same.mean()), 4)} for k, g in check.groupby("state")},
                                             "sources": ["Maharashtra State Agricultural Marketing Board", "Karnataka Krishi Marata Vahini", "Telangana Department of Agricultural Marketing"]}}
    (ROOT / "data/arrivals/summary.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    return result, pairs


def main():
    download(fresh="--fresh" in sys.argv)
    t = parse()
    if OUT.exists():
        t = keep_old_days(pd.read_csv(OUT, parse_dates=["date"]), t)
    t.to_csv(OUT, index=False)
    print(t.groupby("state").agg(rows=("date", "size"), markets=("market", "nunique"), first=("date", "min"), last=("date", "max")).to_string())
    result, pairs = summarise(t)
    print("matched", pairs.groupby("state").size().to_dict(), "| checked against a second official source:", result["crossCheck"])
    for place in ("mh-lasalgaon", "mh-solapur", "ka-bengaluru", "ka-hubballi", "ts-mahboob-manison"):
        print(place, result["markets"].get(place))


if __name__ == "__main__":
    main()
