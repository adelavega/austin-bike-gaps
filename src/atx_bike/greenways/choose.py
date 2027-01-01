"""Run the greenway study step by step. Each step saves to data/outputs/greenways/ and the next one reads it.

    python -m atx_bike.greenways.choose network         # street tables and the network, about 1 minute
    python -m atx_bike.greenways.choose trips           # about 20 s
    python -m atx_bike.greenways.choose pool            # find candidate routes, a few minutes
    python -m atx_bike.greenways.choose screen          # score each one alone on a sample of trips
    python -m atx_bike.greenways.choose select          # pick routes one after another
    python -m atx_bike.greenways.choose budgets lanes   # or green, or both: best spending at rising budgets
    python -m atx_bike.greenways.choose limits          # everything of one kind built at once
    python -m atx_bike.greenways.choose score           # the published routes together, on every trip

``pool`` also tries corridors drawn by someone else when DRAWN exists: a GeoParquet of lines. The published run used the 120
corridors of the repository's earlier greenway study (pull request #3).

The published list (research/greenways/routes.geojson) was edited by hand after ``select``, street by street: routes were
trimmed, joined or dropped. research/greenways/README.md says what was changed and why.
"""

from __future__ import annotations

import csv
import pickle
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from atx_bike.greenways import network as gn
from atx_bike.greenways import routes as rt
from atx_bike.greenways import search as se

OUT = Path("data/outputs/greenways")
FINAL = Path("research/greenways/routes.geojson")
DRAWN = OUT / "drawn_corridors.parquet"
LAMBDAS = {"green": (0.12, 0.3, 0.8), "lanes": (0.15, 0.35, 0.8), "both": (0.2, 0.45, 1.0)}   # metres of easier riding asked of each dollar


def _save(x, name):
    (OUT / f"{name}.pkl").write_bytes(pickle.dumps(x))


def _load(name):
    return pickle.loads((OUT / f"{name}.pkl").read_bytes())


def model(share=1.0, seed=0):
    m = se.Model(gn.build(), _load("trips"))
    if share < 1:
        m.t = se.thin(m.t, share, seed=seed)
    return m


def strict(m, paint=True):
    """The same map, seen by a rider who likes a protected lane just as much as a calmed street. Used to find and to check routes.

    The published scores make a calmed street feel 15% easier than a protected lane. That is fine for comparing a calmed street with a plain one, but
    beside a street that already has protected lanes it counts riders changing streets as a gain. Grover beside Woodrow was the case that showed it.
    ``paint``: a painted lane beside more than 3,000 cars a day counts no better than sharing a street that busy, so the finder stops leaning on it."""
    p = m.n.piece
    m.now, m.then = m.now.copy(), m.then.copy()
    L = (p["len"] * p["hill"]).to_numpy()
    lane = m.kind == gn.LANE
    ok = lane & (m.now <= gn.NEW_LANE_F * L * 1.0001)
    m.now[ok] *= gn.TREATED / gn.NEW_LANE_F
    m.then[ok] = np.minimum(m.then, m.now)[ok]
    m.then[m.kind == gn.BUSY] *= gn.TREATED / gn.NEW_LANE_F
    if paint:
        q = pd.read_parquet(OUT / "quiet_edges.parquet").drop_duplicates("edge_id").set_index("edge_id")["adt_est"]
        cars = q.reindex(p["edge_id"]).fillna(0).to_numpy()
        bad = lane & ~ok & (cars > gn.STUCK_CARS)
        m.now[bad] = m.then[bad] = (L * np.interp(cars, [3000, 6000, 12000], [1.45, 2.2, 3.0]))[bad]
    return m


def forty(m) -> np.ndarray:
    """Pieces of the $40M list of protected lanes."""
    from atx_bike.packages import corrections as cr
    P, _ = cr.load()
    u = [int(i) for r in csv.DictReader(open("research/first_40M_list.csv")) for i in r["units"].split()]
    pc = m.n.edge_piece[P.edge_id[np.isin(P.edge_unit, u)]]
    return pc[pc >= 0]


def published(m):
    """Pieces and crossings of the published routes."""
    f = gpd.read_file(FINAL)
    p = m.n.piece.reset_index(drop=True)
    edge, link = (set(" ".join(f[c].fillna("")).split()) for c in ("streets_built", "links_built"))
    P = np.flatnonzero(p["edge_id"].astype(str).isin(edge) | (p["link_id"].isin(link) & (p["kind"] == gn.LINK)))
    xy = [[float(v) for v in q.split(",")] for s in f["signals_built"].dropna() for q in s.split()]
    C = np.unique(cKDTree(m.n.cross[["x", "y"]].to_numpy()).query(xy)[1]) if xy else np.zeros(0, int)
    return P, C


def show(name, s):
    print(f"{name:28s} easy commutes {s['commute_1.3']:.1f}%  everyday {s['everyday_1.3']:.1f}%  benefit {s['surplus_km']:,.0f}", flush=True)


def main(step, *arg):
    if step == "network":
        gn.tables()
        gn.build(force=True)
    elif step == "trips":
        _save(se.Model(gn.build()).t, "trips")
    elif step == "pool":
        m = strict(model())
        pool = rt.candidates(m, keep=200)
        if DRAWN.exists():
            d = rt.from_lines(m, gpd.read_parquet(DRAWN).to_crs(m.n.piece.crs).geometry)
            pool += [r | {"drawn": i} for i, r in enumerate(d) if r is not None and len(r["build"]) and r["mi"] >= 0.7]
        _save(pool, "pool")
    elif step == "screen":
        _save(rt.screen(strict(model(0.2, 1)), _load("pool"), keep=999), "screened")
    elif step == "select":
        _save(rt.select(strict(model(0.3, 2)), _load("screened")[:80], lam=0.10, picks=24)[0], "chosen")
    elif step == "budgets":
        m = model()
        every, start = m.t, None
        fit = se.thin(every, 0.25, seed=5)
        allow = {"green": m.kind != gn.BUSY, "lanes": m.kind == gn.BUSY, "both": np.ones(len(m.kind), bool)}[arg[0]]
        for lam in LAMBDAS[arg[0]]:                            # largest plan first: growing a small plan traps the search
            m.t = fit
            P, C, cost, _, _, start = m.design(lam, allow=allow, iters=9 if start is None else 6, start=start)
            m.t = every
            show(f"{arg[0]} ${cost / 1e6:.0f}M", m.score(P, C))
    elif step == "limits":
        m = model(0.25, 5)
        can = m.price > 0
        link = (m.kind == gn.LINK) & can & ~m.n.piece["barrier"].isin(list(gn.NO_GO)).to_numpy()
        quiet, lane = (m.kind == gn.QUIET) & can, (m.kind == gn.BUSY) & can
        show("today", m.score())
        for nm, k in (("every quiet street", quiet), ("and every new link", quiet | link), ("every protected lane", lane), ("all of it", quiet | link | lane)):
            show(nm, m.score(np.flatnonzero(k), np.arange(len(m.cprice))))
    elif step == "score":
        m = model()
        P, C = published(m)
        F = forty(m)
        extra = gpd.read_file(FINAL)["extra_crossing_usd"].sum()          # prices the street checks changed by hand
        print(f"published routes: ${(m.price[P].sum() + m.cprice[C].sum() + extra) / 1e6:.1f}M")
        for nm, p, c in (("today", None, None), ("published routes", P, C), ("$40M lane list", F, None), ("both", np.union1d(P, F), C)):
            show(nm, m.score(p, c))
        m.then = m.n.piece["signs"].to_numpy(float)                        # the same routes with signs and humps, but no car blocks
        show("routes, no car blocks", m.score(P, C))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(*sys.argv[1:] or ("",))
