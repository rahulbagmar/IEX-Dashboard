"""Builds GitHub/index.html: the IEX revenue tracker (one self-contained file, data included).

FY19-FY26 from data/hist.csv (the yearly workbooks' own daily results), FY27 onwards from the daily data files by
the rules in revenue.py. Usage: python build_dashboard.py
"""
import csv, datetime as dt, json, os
import fetch_iex as fx, revenue as rv

EPOCH = dt.date(1970, 1, 1)
OUT = os.path.join(fx.ROOT, "GitHub", "index.html")


def main():
    inp = rv.read_inputs()
    cur, prov = rv.compute(inp)
    P, rows = rv.prices(), []

    def add(d, rev, vol, p):
        """day, revenue x7 (Rs cr), volume x6 (MU), certificates (lakh), DAM and RTM price (Rs/unit)"""
        rows.append([(d - EPOCH).days, *(round(v / 1e7, 6) for v in rev), *(round(v / 1000, 4) for v in vol[:6]), round(vol[6] / 1e5, 5),
                     *(round(x, 4) if x is not None else None for x in p)])

    with open(os.path.join(fx.DATA, "hist.csv"), encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            rev = [float(r[k]) for k in rv.SEGS]
            add(dt.date.fromisoformat(r["date"]), rev, [v / 40 for v in rev[:6]] + [rev[6] / float(r["cert_fee"])],
                [float(r[k]) if r[k] else None for k in ("dam_price", "rtm_price")])
    for d, x in sorted(cur.items()):
        add(d, [x[k][0] for k in rv.SEGS], [x[k][1] for k in rv.SEGS], P.get(d.isoformat(), [None, None]))
    days = [r[0] for r in rows]
    if days != list(range(days[0], days[-1] + 1)):
        raise RuntimeError("days missing or repeated in the data; dashboard left as it was")
    last = max(cur)
    data = {"first": "2018-04-01", "asof": last.isoformat(), "rows": rows, "provisional": prov, "fees": inp["fees"][max(inp["fees"])],
            "built": dt.datetime.now(fx.IST).strftime("%d %b %Y %H:%M")}
    with open(os.path.join(fx.ROOT, "template.html"), encoding="utf-8") as fh:
        html = fh.read().replace("/*DATA*/null", json.dumps(data, separators=(",", ":")))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT + ".tmp", "w", encoding="utf-8") as fh:
        fh.write(html)
    os.replace(OUT + ".tmp", OUT)
    print(f"check FY27 to date Rs cr {sum(v[0] for d, x in cur.items() if d < dt.date(2027, 4, 1) for v in x.values()) / 1e7:,.2f}"
          f" | TAM not reported yet for: {', '.join(dt.date.fromisoformat(m).strftime('%b %Y') for m in prov) or 'none'}")
    print(f"Dashboard built: data to {last} ({len(html) // 1024} KB)")


if __name__ == "__main__":
    main()
