"""The South 5th options that go in the report, and the numbers for each one."""
import json
import sys

import numpy as np
import pandas as pd

from atx_bike.greenways.diverter_model import Model
from atx_bike.greenways.diverter_net import S5
from atx_bike.greenways.diverter_plans import Plans
from atx_bike.greenways.diverter_search import near_mask

R, C, CO, JA, GI = "Ramona Street", "Christopher Street", "Columbus Street", "West James Street", "West Gibson Street"
AN, MA, BR, LO, O = "West Annie Street", "West Mary Street", "Brodie Street", "West Live Oak Street", "West Oltorf Street"
J, H, CU, FI, BSR = "Juanita Street", "Herndon Lane", "Cumberland Road", "Fieldcrest Drive", "Barton Springs Road"

# mid-block filters, by block number, in three lines across the grid
NORTH = [("block", 107), ("block", 301), ("block", 273)]  # South 5th, Bouldin, South 3rd: between Columbus and James
MIDDLE = [("block", 479), ("block", 310), ("block", 264), ("block", 10)]  # South 5th, Bouldin, South 3rd, South 2nd: just north of Live Oak
SOUTH = [("block", 484), ("block", 166)]  # South 5th, South 6th: just south of Oltorf
# half closures: (block, heading) cars may not enter; they may still leave, and bikes go both ways
END = [("enter", 826, "S")]  # at South Center: no driving south into the last block of Garden Villa, which meets Banister
HALF = [("enter", 106, "S"), ("enter", 303, "S"),  # at Christopher: no driving south into South 5th or Bouldin
        ("enter", 479, "N"), ("enter", 310, "N"), ("enter", 480, "S"),  # at Live Oak: not north into South 5th or Bouldin, nor south into South 5th
        ("enter", 484, "N")] + END  # at Juanita: no driving north into South 5th
MARY = [("enter", 690, "N")]  # optional eighth, at Mary: no driving north into South 5th
# The smallest plans, on South 5th alone. The best of every pair of half closures, and of 671 sets of three, by average traffic
TWO = [("enter", 479, "N"), ("enter", 480, "S")]  # at Live Oak: no driving into South 5th from either side
THREE = TWO + [("enter", 484, "N")]  # and at Juanita, no driving north
# full filters on South 5th alone: Annie to Mary, just south of Live Oak, just south of Oltorf. Farther north they send cars to Bouldin
ALONE = [("block", 690), ("block", 480), ("block", 484)]
BLOCK = [("oneway", "5", AN, MA, "N")]  # optional: Annie to Mary, cars northbound only, bikes both ways


def one_way(*parts):
    """One-way stretches as (from, to, direction cars may drive). The route is Dawson north of Christopher."""
    out = []
    for a, b, d in parts:
        if a == BSR:
            out.append(("oneway", "D", BSR, C, d))
            if b != C:
                out.append(("oneway", "5", C, b, d))
        else:
            out.append(("oneway", "5", a, b, d))
    return out


ALTERNATE = one_way((BSR, C, "N"), (C, AN, "S"), (AN, MA, "N"), (MA, LO, "S"), (LO, O, "N"), (O, H, "S"), (H, CU, "N"))
STRAIGHT = one_way((BSR, CU, "N"))

OPTIONS = {
    "today": [],
    "three": THREE,
    "two": TWO,
    "half": HALF,
    "half_mary": HALF + MARY,
    "filters": NORTH + MIDDLE + SOUTH + END,
    "filters_block": NORTH + MIDDLE + SOUTH + END + BLOCK,
    "comox": ALTERNATE + NORTH[1:] + MIDDLE[1:] + END,
    "first": NORTH + MIDDLE,
    "alone": ALONE,
    "comox_alone": ALTERNATE,
    "straight": STRAIGHT,
    "light": [("ban", "D", BSR, "EWN", "S"), ("ban", "B", BSR, "EWN", "S"), ("ban", "5", O, "EWS", "N"), ("ban", "5", O, "EWN", "S")],
}


def clock(m, ft, fs):
    """Fastest clock time between every pair of zones, without taste or noise."""
    keep = m.par, m.seg_noise, m.slow, m.draws
    m.par = dict(local=1.0, collector=1.0, art=1.0, sig=1.0)
    m.seg_noise, m.slow, m.draws = np.ones((1, len(m.s))), np.array([1.2]), 1
    r = m.route(ft, fs)
    m.par, m.seg_noise, m.slow, m.draws = keep
    return r["time"][:, 0, :].astype(float)


def share(x, w, at):
    o = np.argsort(x)
    c = np.cumsum(w[o]) / w.sum()
    return float(x[o][np.searchsorted(c, at)])


def report(case, draws=10, names=None, seed=5, slow_after=1.0, **par):
    m = Model(draws=draws, seed=seed)
    if par:
        m.par.update(par)
    P = Plans(m)
    s = m.s
    od = np.load(S5 / f"od_page_{case}.npy")
    loc, far = near_mask(P)
    col = far
    L = s.m.values
    r0, _, v0, lost0, _ = P.run([], od)
    ft0 = np.zeros(len(P.E), bool)
    t0 = clock(m, ft0, np.zeros(m.n, bool))
    ng = m.ng
    units = m.z.units.values[m.homes]
    out = {}
    first = np.flatnonzero((s.name == "South 1st Street") & (s.ow == 0) & (s.gate == ""))
    yb, yo = P.y("5", "West Oltorf Street"), P.y("5", CU)
    y = s.geometry.interpolate(0.5, normalized=True).y.values
    first = first[(y[first] > yo) & (y[first] < P.y("D", BSR))]
    boul = np.flatnonzero((s.name == "Bouldin Avenue") & (y > P.y("B", AN)))
    for k in names or OPTIONS:
        ft, fs, sites = P.build(OPTIONS[k])
        r = m.route(ft, fs, slow=np.repeat(np.where(s.name == "South 1st Street", slow_after, 1.0), 2) if k != "today" else 1.0)
        v = m.two_way(m.flows(r, od))
        lost = float((od * (r["arr"] < 0).mean(1)).sum() - (od * (r0["arr"] < 0).mean(1)).sum())
        t = clock(m, ft, fs)
        w_out, w_in = od[ng:], od[:, ng:].T
        d_out, d_in = np.nan_to_num(t[ng:] - t0[ng:]), np.nan_to_num((t[:, ng:] - t0[:, ng:]).T)
        add = ((d_out * w_out).sum(1) + (d_in * w_in).sum(1)) / np.maximum(w_out.sum(1) + w_in.sum(1), 1e-9)
        q = pd.DataFrame({"name": s.name, "block": s.block, "v0": v0, "v": v, "loc": loc, "col": col, "m": L})
        q = q.groupby(["name", "block"]).agg(v0=("v0", "max"), v=("v", "max"), loc=("loc", "max"), col=("col", "max"), m=("m", "sum")).reset_index()
        q["d"] = q.v - q.v0
        rt = P.route
        o = np.flatnonzero((y[rt] > yo) & np.isin(s.name.values[rt], ["South 5th Street", "Dawson Road"]))  # north of Cumberland
        w = np.setdiff1d(np.arange(len(rt)), o)  # Cumberland to Banister
        near = q[q["loc"] & (q.name != "")]
        bad = near[(near.d > 100) & (near.v > 1000)]
        top = near[near.d > 0].sort_values("d", ascending=False).head(6)
        ctop = q[q.col].sort_values("d", ascending=False).drop_duplicates("name").head(6)
        sec = {a: [int(z) for z in b] for a, b in P.summary(v0, v).items()}
        h = units > 0
        out[k] = dict(
            sections=sec,
            route_mean=float(np.average(v[rt], weights=L[rt])), north_mean=float(np.average(v[rt][o], weights=L[rt][o])), north_max=float(v[rt][o].max()),
            south_mean=float(np.average(v[rt][w], weights=L[rt][w])), south_max=float(v[rt][w].max()), route_max=float(v[rt].max()), all1500=float(np.average(v[rt] < 1500, weights=L[rt])),
            under1000=float(np.average(v[rt][o] < 1000, weights=L[rt][o])), under1500=float(np.average(v[rt][o] < 1500, weights=L[rt][o])),
            bouldin=float(np.average(v[boul], weights=L[boul])), bouldin_max=float(v[boul].max()), first=float(np.average(v[first], weights=L[first])),
            local_up=[(a.name if False else a[1], int(a.v0), int(a.v)) for a in top.itertuples()], bad=[(a[1], int(a.block), int(a.v0), int(a.v)) for a in bad.itertuples()],
            coll_up=[(a[1], int(a.v0), int(a.v)) for a in ctop.itertuples()],
            local_miles=float((v * L)[loc].sum() / 1609.344), lost=lost,
            sec_p50=share(add[h], units[h], 0.5), sec_p90=share(add[h], units[h], 0.9), sec_max=float(add[h].max()),
            homes_30s=int(units[add > 30].sum()), homes_60s=int(units[add > 60].sum()), homes_120s=int(units[add > 120].sum()), homes=int(units.sum()),
            over=[round(float(x), 2) for x in ((L * (loc & (v0 > 1000))).sum() / 1609.344, (L * (loc & (v > 1000))).sum() / 1609.344)], local0=float((v0 * L)[loc].sum() / 1609.344),
            route=[(a, int(b), int(c)) for a, b, c in zip(s.block.values[rt], v0[rt], v[rt])],
            volumes=[int(x) for x in v], added=[round(float(x), 1) for x in add], sites=[(a, None if p is None else [float(p[0]), float(p[1])], list(it)) for a, p, it in sites],
        )
    return out, m, P


def show(out, case):
    for k, a in out.items():
        print(f"\n{case} {k}: lost {a['lost']:.1f} | S5 north of Cumberland {a['north_mean']:.0f} max {a['north_max']:.0f} <1000 {a['under1000']:.0%} <1500 {a['under1500']:.0%} | south of it {a['south_mean']:.0f} max {a['south_max']:.0f} | all {a['route_mean']:.0f} <1500 {a['all1500']:.0%} | sections {[x[1] for x in a['sections'].values()]} max {[x[3] for x in a['sections'].values()]}")
        print(f"   Bouldin {a['bouldin']:.0f} max {a['bouldin_max']:.0f} | S 1st {a['first']:.0f} | local miles {a['local0']:.0f}>{a['local_miles']:.0f}, over 1000 {a['over']} | added s: p50 {a['sec_p50']:.0f} p90 {a['sec_p90']:.0f} max {a['sec_max']:.0f}; homes >30s {a['homes_30s']} >60s {a['homes_60s']} >120s {a['homes_120s']} of {a['homes']}")
        print("   local", a["local_up"], "| over 1000 and up", a["bad"])
        print("   collectors", a["coll_up"])


if __name__ == "__main__":
    case = sys.argv[1]
    f = S5 / f"options_{case}.json"
    out, m, P = report(case, names=["today"] + sys.argv[2].split(",") if len(sys.argv) > 2 else None)
    kept = json.loads(f.read_text()) if len(sys.argv) > 2 and f.exists() else {}  # named plans replace only themselves
    f.write_text(json.dumps({**kept, **out}, default=lambda x: x.item()))
    show(out, case)
