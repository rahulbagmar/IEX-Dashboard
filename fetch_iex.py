"""Fetches IEX daily market data straight from iexindia.com and merges it into data/*.csv.

Range: from the last complete day held minus 5 days (picks up revisions) to yesterday, India time. Days already
held are replaced. Day-ahead markets are fetched one day further, because a day's revenue counts the auction held
that day for delivery the next day. RTM is checked against IEX's 15-minute data, which wins where the two differ.
Usage: python fetch_iex.py [FROM TO]      (dates as YYYY-MM-DD)
"""
import calendar, collections, csv, datetime as dt, os, re, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")
BASE = "https://www.iexindia.com/market-data/"
START = dt.date(2026, 4, 1)                     # earlier years are fixed in data/hist.csv
ONE = dt.timedelta(days=1)
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
PAGES = {"dam": "day-ahead-market", "gdam": "green-day-ahead-market", "hpdam": "high-price-day-ahead-market", "rtm": "real-time-market"}
TAM = ["date", "tam_daily", "tam_weekly", "gtam_daily", "gtam_other", "dac", "intraday", "gdac", "gintraday"]
REC = ["date", "buy_bids", "sell_bids", "cleared", "value", "participants"]
OBJ = re.compile(r'\{"(?:date|tradeDate|year)":"[^{}]*\}')
FLD = re.compile(r'"([A-Za-z_]+)":(?:"([^"]*)"|([-\d.]+|null))')

num = lambda z: float(z) if z not in ("", None, "-") else 0.0
iso = lambda s: dt.datetime.strptime(s, "%d-%m-%Y").date().isoformat()
dmy = lambda d: d.strftime("%d-%m-%Y")


def get(path, tries=4):
    for t in range(tries):
        try:
            rq = urllib.request.Request(BASE + path, headers={"User-Agent": "Mozilla/5.0"})
            h = urllib.request.urlopen(rq, timeout=60).read().decode("utf-8", "replace").replace('\\"', '"')
            return [{a: (b or ("" if c == "null" else c)) for a, b, c in FLD.findall(m)} for m in OBJ.findall(h)]
        except Exception as e:                   # noqa: BLE001 - retried, then raised
            err = e
            time.sleep(3 * (t + 1))
    raise RuntimeError(f"{err} for {path}")


def parts(a, b, half=False):
    while a <= b:
        e = dt.date(a.year, a.month, calendar.monthrange(a.year, a.month)[1])
        if half and a.day <= 15:
            e = a.replace(day=15)
        yield a, min(b, e)
        a = e + ONE


def read(name):
    p = os.path.join(DATA, name + ".csv")
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as fh:
        return {r["date"]: r for r in csv.DictReader(fh)}


def merge(name, new, cols=None):
    old = read(name)
    new = {k: {**r, "date": k} for k, r in new.items()}
    changed = [k for k in new if k in old and any(num(old[k].get(c)) != num(new[k].get(c)) for c in new[k] if c != "date")]
    added = [k for k in new if k not in old]
    old.update(new)
    cols = cols or list(dict.fromkeys(c for r in old.values() for c in r))
    p = os.path.join(DATA, name + ".csv")
    with open(p + ".tmp", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, cols, extrasaction="ignore"); w.writeheader()
        w.writerows(old[k] for k in sorted(old))
    os.replace(p + ".tmp", p)
    print(f"  {name}: {len(added)} new, {len(changed)} revised{' ' + ', '.join(changed) if changed else ''}, last {max(old)}")


def snapshot(kind, a, b, interval="DAILY"):
    return get(f"{PAGES[kind]}/market-snapshot?interval={interval}&dp=SELECT_RANGE&showGraph=false&toDate={dmy(b)}&fromDate={dmy(a)}")


def blocks15(a, b):
    n, total = collections.Counter(), {}
    for r in snapshot("rtm", a, b, "ONE_FOURTH_HOUR"):
        k = iso(r["date"])
        if r["period"][:1].isdigit():
            n[k] += 1
        elif r["period"].startswith("Total (MWh"):
            total[k] = r
    return n, total


def fetch_rtm(a, b):
    """A day counts once its 15-minute data has all 96 blocks. IEX sometimes answers with a few missing, so an
    incomplete day is asked for again on its own; if still short 3 days later, what IEX shows is used and logged."""
    daily = {iso(r["date"]): r for r in snapshot("rtm", a, b) if r.get("date")}
    n, total = blocks15(a, b)
    out = {}
    for k, r in daily.items():
        d = dt.date.fromisoformat(k)
        for _ in range(3):
            if n[k] >= 96 and k in total:
                break
            time.sleep(2)
            n1, t1 = blocks15(d, d); n[k] = n1[k]; total.update(t1)
        if n[k] < 96 or k not in total:
            if k not in total or d > dt.datetime.now(IST).date() - 3 * ONE:
                print(f"  rtm {k}: {n[k]} of 96 blocks out, waiting"); continue
            print(f"!! rtm {k}: IEX shows only {n[k]} of 96 blocks; used as shown")
        r = dict(r); t = total[k]
        if abs(num(t["final_scheduled_volume"]) - num(r["final_scheduled_volume"])) > 5:
            print(f"  rtm {k}: daily page {r['final_scheduled_volume']} MWh, 15-minute data {t['final_scheduled_volume']} MWh; 15-minute data used")
            for c in ("purchase_bid", "sell_bid", "mcv", "final_scheduled_volume"):
                r[c] = t[c]
        out[k] = r
    return out


def fetch_trades(a, b):
    q = f"?reportType=TRADE_DATE_WISE&dp=SELECT_RANGE&toDate={dmy(b)}&fromDate={dmy(a)}&contractType=ALL"
    days = {}
    d = a
    while d <= b:
        days[d.isoformat()] = dict.fromkeys(TAM[1:], 0.0); d += ONE
    for path, names in (("intra-day-ahead-contingency/trade-details" + q, ("tam_daily", "tam_weekly", "dac", "intraday")),
                        ("green-intra-day/g-market-data" + q + "&solarType=ALL", ("gtam_daily", "gtam_other", "gdac", "gintraday"))):
        rows = [r for r in get(path) if r.get("tradeDate")]
        if not rows:
            raise RuntimeError(f"no trades returned for {a} to {b}: {path.split('?')[0]}")
        col = {"DAILY": names[0], "DAC": names[2], "INTRADAY": names[3]}
        for r in rows:
            k = iso(r["tradeDate"])
            if k in days:
                days[k][col.get(r["contractType"].upper(), names[1])] += num(r.get("totalTradedVolume"))
    return {k: {"date": k, **{c: round(v, 4) for c, v in x.items()}} for k, x in days.items()}


def fetch_rec(year):
    out, seen = {}, set()
    for r in get(f"REC-market-from-dec22?year={year}&instrumentType=BOTH&viewGraph=false&toDate=12&fromDate=1"):
        if not re.match(r"\d\d-\d\d-\d{4}$", r.get("date", "")) or (r["date"], r.get("type")) in seen:
            continue
        seen.add((r["date"], r.get("type")))
        v = num(r.get("cleared_volume"))
        q = out.setdefault(iso(r["date"]), dict.fromkeys(REC[1:], 0.0))
        for c, x in (("buy_bids", num(r.get("buy_bids"))), ("sell_bids", num(r.get("sell_bids"))), ("cleared", v),
                     ("value", v * num(r.get("cleared_price"))), ("participants", num(r.get("no_of_participants")))):
            q[c] += x
    return {k: {"date": k, **v} for k, v in out.items() if v["cleared"] > 0 and k >= START.isoformat()}


def complete_to():
    """Last day with every input held: RTM and trades that day, day-ahead auctions for delivery the next day."""
    S = {k: read(k) for k in ("dam", "gdam", "hpdam", "rtm", "tam")}
    d = START
    while d.isoformat() in S["rtm"] and d.isoformat() in S["tam"] and all((d + ONE).isoformat() in S[k] for k in ("dam", "gdam", "hpdam")):
        d += ONE
    return d - ONE


def update(a=None, b=None):
    """Returns True if every market answered. A market that fails keeps the data already held."""
    a = max(START, a or complete_to() - 5 * ONE)
    b = b or dt.datetime.now(IST).date() - ONE
    print(f"Fetching {a} to {b}")
    snap = lambda k: lambda x, y: {iso(r["date"]): r for r in snapshot(k, x, y) if r.get("date")}
    jobs = [(k, snap(k), x, y) for k in ("dam", "gdam", "hpdam") for x, y in parts(a, b + ONE)]
    jobs += [("rtm", fetch_rtm, x, y) for x, y in parts(a, b, True)] + [("tam", fetch_trades, x, y) for x, y in parts(a, b, True)]
    jobs += [("rec", lambda y, _: fetch_rec(y), y, None) for y in range(a.year, b.year + 1)]
    res, ok = collections.defaultdict(dict), True
    with ThreadPoolExecutor(3) as pool:
        fs = [(j[0], pool.submit(j[1], j[2], j[3])) for j in jobs]
        for k, f in fs:
            try:
                res[k].update(f.result())
            except Exception as e:               # noqa: BLE001 - one market failing must not stop the others
                ok = False; print(f"!! {k} fetch failed, keeping the data already held: {e}")
    for k, new in res.items():
        if new:
            merge(k, new, {"tam": TAM, "rec": REC}.get(k))
    return ok


if __name__ == "__main__":
    update(*[dt.date.fromisoformat(x) for x in sys.argv[1:3]])
    print("Complete to", complete_to())
