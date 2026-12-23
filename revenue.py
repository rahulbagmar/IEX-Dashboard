"""Daily IEX revenue (Rs) from data/*.csv, by the same rules as the yearly workbooks.

Revenue = volume x fee per side x 2 sides. Fees and IEX's reported months are in data/inputs.json.
TAM: trades found are matched to the reported month (scaled down if above it, the shortfall spread evenly per day
if below). A month IEX has not reported counts only the trades found.
"""
import calendar, datetime as dt, json, os
import fetch_iex as fx

INPUTS = os.path.join(fx.DATA, "inputs.json")
SEGS = ["dam", "rtm", "gdam", "hpdam", "tam", "dac", "cert"]
ONE = dt.timedelta(days=1)


def read_inputs():
    """Fees (Rs per MWh or certificate, both sides) by FY and IEX's reported months, from data/inputs.json."""
    with open(INPUTS, encoding="utf-8") as fh:
        return json.load(fh)


def fy_of(d):
    return d.year + (d.month >= 4)


def match(tracked, reported, days):
    """(scale, MWh spread per day) for a month's trades, both in MWh."""
    if reported is None:
        return 1.0, 0.0
    return (min(1.0, reported / tracked) if tracked else 1.0), max(0.0, reported - tracked) / days


def compute(inp):
    """{date: {seg: (Rs, MWh or certificates)}} from 1 Apr 2026 to the last complete day; plus unreported months."""
    S = {k: fx.read(k) for k in ("dam", "gdam", "hpdam", "rtm", "tam", "rec")}
    end, n = fx.complete_to(), fx.num
    vol = lambda k, d: n(S[k][d.isoformat()]["total_final_scheduled_volume" if k == "gdam" else "final_scheduled_volume"])
    out, provisional, m = {}, [], fx.START
    while m <= end:
        nd = calendar.monthrange(m.year, m.month)[1]
        days = [m + i * ONE for i in range(nd) if m + i * ONE <= end]
        T = {d: {c: n(v) for c, v in S["tam"][d.isoformat()].items() if c != "date"} for d in days}
        rep = inp["reported"].get(m.isoformat(), {})
        full = len(days) == nd
        if (rep.get("tam") is None or rep.get("green") is None or not full):
            provisional.append(m.isoformat())
        tot = lambda cs: sum(T[d][c] for d in days for c in cs)
        b, bs = match(tot(["tam_daily", "tam_weekly", "dac", "intraday"]), rep["tam"] * 1000 if full and rep.get("tam") is not None else None, nd)
        gt = rep["green"] * 1000 - sum(vol("gdam", d + ONE) for d in days) if full and rep.get("green") is not None else None
        g, gs = match(tot(["gtam_daily", "gtam_other", "gdac", "gintraday"]), gt, nd)
        for d in days:
            t, fee = T[d], inp["fees"].get(f"FY{fy_of(d) % 100:02d}") or list(inp["fees"].values())[-1]
            v = {"dam": vol("dam", d + ONE), "rtm": vol("rtm", d), "gdam": vol("gdam", d + ONE), "hpdam": vol("hpdam", d + ONE),
                 "tam": (t["tam_daily"] + t["tam_weekly"]) * b + bs + (t["gtam_daily"] + t["gtam_other"]) * g + gs,
                 "dac": (t["dac"] + t["intraday"]) * b + (t["gdac"] + t["gintraday"]) * g,
                 "cert": n(S["rec"].get(d.isoformat(), {}).get("cleared"))}
            out[d] = {k: (x * fee[k], x) for k, x in v.items()}
        m = days[-1].replace(day=nd) + ONE
    return out, provisional


def prices():
    """Average clearing price (Rs/unit) by delivery date: {date: [DAM, RTM]}, FY27 onwards."""
    P = {}
    for i, k in enumerate(("dam", "rtm")):
        for d, r in fx.read(k).items():
            if r.get("mcp"):
                P.setdefault(d, [None, None])[i] = float(r["mcp"]) / 1000
    return P
