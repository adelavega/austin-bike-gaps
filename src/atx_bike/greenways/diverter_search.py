"""Search over mid-block diverter sites near South 5th, to test whether a hand-picked set can be beaten."""
import sys
import time

import numpy as np
import pandas as pd

from atx_bike.greenways.diverter_model import Model
from atx_bike.greenways.diverter_net import M, S5
from atx_bike.greenways.diverter_plans import Plans

STREETS = ["Dawson Road", "South 5th Street", "Bouldin Avenue", "South 3rd Street", "South 2nd Street", "South 6th Street", "South 4th Street", "Oak Crest Avenue", "West Live Oak Street", "West Johanna Street", "Herndon Lane", "Juanita Street", "West Gibson Street"]
COLLECTORS = {"West Mary Street", "East Mary Street", "West Live Oak Street", "Cumberland Road", "Clawson Road", "Southridge Drive", "Lightsey Road", "Banister Lane", "Barton Skyway", "Del Curto Road", "South Center Street"}


def side_masks(P):
    """Local streets and collectors other than the bikeway. Levels come from the City street plan."""
    m = P.m
    s = m.s
    lv = pd.read_parquet(S5 / "level.parquet").level.reindex(s.block).fillna(1).values
    ok = (s.gate == "").values & (s.m.values > 12) & (m.rank < 4) & ~np.isin(np.arange(len(s)), P.route)
    col = ok & (s.name.isin(COLLECTORS).values | ((lv >= 2) & (s.name != "").values))
    return ok & ~col, col


def candidates(P):
    s = P.m.s
    y1 = P.y("5", "Cumberland Road")
    q = s[(s.half == 1) & s.name.isin(STREETS)]
    out = {}
    for b in q.block:
        n = f"mid{b}"
        if P.m.pts[n][1] > y1 - 100:
            out[int(b)] = P.at(n, lambda e, f: True)
    return out


def near_mask(P):
    """Local streets of the neighborhood itself: west of South 1st, east of the railroad, north of Banister."""
    s = P.m.s
    loc, col = side_masks(P)
    near = np.zeros(len(s), bool)
    from atx_bike.greenways.diverter_net import FT
    import geopandas as gpd

    p = s.geometry.interpolate(0.5, normalized=True)
    first = s[s.name == "South 1st Street"].geometry.union_all()
    c = np.vstack([np.asarray(g.coords)[:, :2] for g in first.geoms])
    x1 = c[np.argmin(np.abs(c[:, 1][None] - p.y.values[:, None]), 1), 0]
    west = p.x.values < x1 - 20
    reach = P.line.buffer(3300)
    rail = s[s.name.isin(["South Lamar Boulevard", "Clawson Road", "Del Curto Road", "Lightsey Road", "Thornton Road", "Southridge Drive", "Kinney Avenue", "Evergreen Avenue"])].geometry.union_all()
    near = west & p.within(reach).values & (p.distance(rail).values > 350)
    return loc & near, (loc & ~near) | col


def measure(P, F, ft, fs=None):
    """Bikeway excess, side-street gains, collector gains, extra driving (car-miles a day) and trips cut off."""
    x, lost, _ = F.flow(ft, fs)
    v, v0 = P.m.two_way(x), P.m.two_way(F.base)
    L = P.m.s.m.values / 1609.344
    near, far = P.masks
    d = np.maximum(v - v0, 0)
    a = (L[P.route] * np.maximum(v[P.route] - 600, 0)).sum()
    b = (L * d * np.where(v > 1000, 3, 1))[near].sum()
    c = 0.25 * (L * d)[far].sum()
    e = 0.5 * max(((v - v0) * L)[P.m.s.gate == ""].sum(), 0)
    return np.array([a, b, c, e]), lost, v


def main(start, seconds, seed, out, case="2015"):
    from atx_bike.greenways.diverter_fast import Fast

    m = Model(draws=10)
    P = Plans(m)
    F = Fast(m, np.load(S5 / f"od10_{case}.npy").astype(np.float64))
    P.masks = near_mask(P)
    C = candidates(P)
    keys = sorted(C)
    rng = np.random.default_rng(seed)
    none = np.zeros(len(P.E), bool)
    xy = {k: np.array(m.pts[f"mid{k}"]) for k in keys}
    seen = {}

    def val(S):
        S = frozenset(S)
        if S not in seen:
            x, lost, _ = measure(P, F, np.any([C[k] for k in S], axis=0) if S else none)
            seen[S] = (x.sum() + 30 * len(S) + 50 * lost, x, lost)
        return seen[S][0]

    cur = frozenset(start)
    J = val(cur)
    best = (J, cur)
    t0 = time.time()
    while time.time() - t0 < seconds:
        T = 100.0 * (1 - (time.time() - t0) / seconds) + 5
        S = set(cur)
        u = rng.random()
        if (u < 0.35 and len(S) < 8) or not S:
            S.add(int(rng.choice(keys)))
        elif u < 0.55:
            S.discard(int(rng.choice(sorted(S))))
        else:
            k = int(rng.choice(sorted(S)))
            near = sorted(keys, key=lambda q: np.hypot(*(xy[q] - xy[k])))[1:9]
            S.discard(k)
            S.add(int(rng.choice(near)))
        n = val(S)
        if n < J or rng.random() < np.exp((J - n) / T):
            cur, J = frozenset(S), n
            if J < best[0]:
                best = (J, cur)
    names = m.s.drop_duplicates("block").set_index("block").name
    with open(out, "w") as g:
        g.write(f"no diverters {val(frozenset()):.0f}, evaluations {len(seen)}\n")
        rows = sorted(seen.items(), key=lambda x: x[1][0])[:8] + ([(frozenset(start), seen[frozenset(start)])] if start else [])
        for S, (j, x, lost) in rows:
            g.write(f"{j:.0f} n={len(S)} parts {[int(v) for v in x]} cut off {lost:.0f} " + ", ".join(f"{names[k]}#{k}" for k in sorted(S)) + "\n")


if __name__ == "__main__":
    a = sys.argv
    main([int(x) for x in a[1].split(",") if x], float(a[2]), int(a[3]), a[4], *a[5:6])
