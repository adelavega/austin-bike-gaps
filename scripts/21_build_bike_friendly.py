#!/usr/bin/env python3
"""Map the parts of Austin where most of what is nearby is already a calm bike ride away.

    PYTHONPATH=src python scripts/21_build_bike_friendly.py           # about 10 s
    PYTHONPATH=src python scripts/21_build_bike_friendly.py --check   # also how much the ranking depends on the method

Every 2020 Census block with residents gets the score that docs/front-door.html shows there: of the jobs, groceries, schools, parks,
libraries, clinics and frequent bus stops within 3 miles, the share with a calm route no more than 30% longer than the direct one,
averaged over the kinds that exist nearby. Where fewer than four of the seven kinds do, that share says little (one reachable park would
mean 100%), so the map marks those spots as having too little nearby to score.

The page can also color and rank by how many places are a calm ride away. That "places score" compares each block with what residents reach
today, one kind of place at a time so jobs do not swamp libraries: 80 means more than 80% of residents can. Every block has one. ``scripts/score_blocks.js`` runs that page's own routing code, so rebuild this after script 17.

Inputs:
  - docs/front-door.html               the calm network, the places and the routing code (script 17)
  - docs/spending-map/data.js          city outline, water, freeways and place names (script 20)
  - data/raw/census, data/raw/coa      2020 blocks, the city limits, Neighborhood Reporting Areas (script 01, groups census and coa_arcgis)

Outputs:
  - docs/bike-friendly/data.js         the map's hexagons and the neighborhood table
  - docs/data/bike_friendly_neighborhoods.csv

The page itself is docs/bike-friendly/index.html, with map.js and page.css. They are edited by hand. The numbers in its text are
printed at the end of this script, the ones on method by ``--check``.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from atx_bike.config import load_config
from atx_bike.spatial import load_austin_boundary

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
OUT = DOCS / "bike-friendly"
CATS = ["jobs", "groceries", "schools", "parks", "libraries", "clinics", "bus_stops"]     # the order on the From Your Door page
HEX_M = 500.0                  # width of a hexagon, flat side to flat side
KINDS = 4                      # a spot with fewer kinds of place nearby gets no score
LEAST = 1000                   # neighborhoods with fewer residents are on the map but not ranked, nor are those where most residents have too little nearby
NAMES = {"RMMA": "Mueller", "UT": "UT campus", "MLK": "MLK", "MLK-183": "MLK-183", "LBJ": "LBJ", "UPPER BOGGY CREEK": "Upper Boggy Creek (Cherrywood)",
         "SOUTH RIVER CITY": "South River City (Travis Heights)", "WEST AUSTIN NEIGHBORHOOD GROUP": "West Austin (Tarrytown)"}


def title(s: str) -> str:
    return NAMES.get(s) or s.replace("--", " / ").title()


def score_blocks(lonlat: np.ndarray, miles: float = 3) -> np.ndarray:
    """One row per home: nearby, calm today, calm once construction is done; each with the seven kinds of place."""
    with tempfile.TemporaryDirectory() as tmp:
        a, b = Path(tmp) / "homes.json", Path(tmp) / "scores.json"
        a.write_text(json.dumps(np.round(lonlat, 6).tolist()))
        subprocess.run(["node", str(ROOT / "scripts" / "score_blocks.js"), str(a), str(b), str(miles)], check=True)
        return np.array(json.loads(b.read_text()), float)


def share(calm: np.ndarray, near: np.ndarray) -> np.ndarray:
    """Percent of what is nearby, as a plain average over the kinds of place that exist nearby. 0 where there is nothing."""
    has = near > 0
    return 100 * np.where(has, calm / np.where(has, near, 1), 0).sum(1) / np.maximum(has.sum(1), 1)


def percentile(v: np.ndarray, among: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Percent of residents (values ``among``, weights ``w``) below each value, counting half of those level with it."""
    o = np.argsort(among)
    c = np.r_[0, np.cumsum(w[o])]
    return 50 * (c[np.searchsorted(among[o], v, "left")] + c[np.searchsorted(among[o], v, "right")]) / c[-1]


def places_score(calm: np.ndarray, today: np.ndarray, w: np.ndarray) -> np.ndarray:
    """How many places are a calm ride away, as a percentile of residents today: the average over the kinds, then ranked again."""
    mix = lambda a: np.mean([percentile(a[:, i], today[:, i], w) for i in range(a.shape[1])], axis=0).round(9)  # noqa: E731
    return percentile(mix(calm), mix(today), w)


def mean_by(key: pd.Series, v: np.ndarray, w: np.ndarray) -> pd.DataFrame:
    d = pd.DataFrame(v * w[:, None]).groupby(key.to_numpy()).sum()
    return d.div(pd.Series(w).groupby(key.to_numpy()).sum(), axis=0)


def hexes(x: np.ndarray, y: np.ndarray, size: float) -> tuple[np.ndarray, np.ndarray]:
    """Column and row of the pointy-top hexagon each point is in (axial coordinates; map.js does the same)."""
    q, r = (np.sqrt(3) / 3 * x - y / 3) / size, 2 / 3 * y / size
    s = -q - r
    a, b, c = np.rint(q), np.rint(r), np.rint(s)
    da, db, dc = abs(a - q), abs(b - r), abs(c - s)
    a = np.where((da > db) & (da > dc), -b - c, a)
    b = np.where(~((da > db) & (da > dc)) & (db > dc), -a - c, b)
    return a.astype(int), b.astype(int)


def main() -> None:
    cfg = load_config()
    austin = load_austin_boundary(cfg).to_crs(cfg.metric_crs).geometry.iloc[0]
    x0, _, _, y1 = austin.bounds                                     # the corner that the spending map's units count from
    base = json.loads((DOCS / "spending-map" / "data.js").read_text().removeprefix("const D=").rstrip().rstrip(";"))

    k = gpd.read_parquet(cfg.raw_dir / "census" / "census_blocks_2020_austin.parquet").to_crs(cfg.metric_crs)
    k["geometry"] = k.representative_point()
    k = k[(k["POP20"] > 0) & k.within(austin)].reset_index(drop=True)
    pop, ll = k["POP20"].to_numpy(float), k.to_crs(4326).geometry
    lonlat = np.c_[ll.x, ll.y]
    near, now, soon = score_blocks(lonlat).transpose(1, 0, 2)
    k["now"], k["soon"], k["rated"] = share(now, near), share(soon, near), (near > 0).sum(1) >= KINDS

    k["many"], k["many_soon"] = places_score(now, now, pop), places_score(soon, now, pop)

    hood = gpd.read_parquet(cfg.raw_dir / "coa" / "neighborhoods.parquet").to_crs(cfg.metric_crs)
    hood["geometry"] = shapely.make_valid(hood.geometry.to_numpy())
    hood["name"] = hood["NEIGHNAME"].map(title)
    got = gpd.sjoin(k, hood[["name", "geometry"]], how="left")
    k["hood"] = got[~got.index.duplicated()]["name"].fillna("")

    # ---- neighborhoods
    vals = np.c_[k["now"], k["soon"], now, k["many"], k["many_soon"], k["rated"]]
    t = mean_by(k["hood"], vals, pop)
    t.columns = ["calm_share_today", "calm_share_after_construction", *CATS, "places_score_today", "places_score_after_construction", "rated"]
    t.insert(0, "residents", k.groupby("hood")["POP20"].sum())
    t = t.drop(index="", errors="ignore").sort_values("calm_share_today", ascending=False)
    small, t = t[t["residents"] < LEAST], t[t["residents"] >= LEAST]
    t.loc[t["rated"] < 0.5, ["calm_share_today", "calm_share_after_construction"]] = np.nan
    t = t.drop(columns="rated").sort_values("calm_share_today", ascending=False)          # those with no share come last
    csv = t.round({**{c: 1 for c in t.columns}, "jobs": 0}).rename_axis("neighborhood").reset_index()
    csv.insert(0, "rank_by_share", t["calm_share_today"].rank(ascending=False, method="first").astype("Int64").array)
    csv.insert(1, "rank_by_places", t["places_score_today"].rank(ascending=False, method="first").astype(int).to_numpy())
    csv.to_csv(DOCS / "data" / "bike_friendly_neighborhoods.csv", index=False)

    def path(g, tol: float = 60) -> str:
        out = []
        for p in getattr(g, "geoms", [g]):
            if p.geom_type == "Polygon" and p.area > 20_000:
                a = shapely.get_coordinates(p.exterior.simplify(tol))
                a = (np.c_[a[:, 0] - x0, y1 - a[:, 1]] / 10).round().astype(int)
                out.append("M" + "L".join(f"{i} {j}" for i, j in a[:-1]) + "z")
        return "".join(out)

    order = {n: [int(s) if pd.notna(s) else 999, int(m)] for n, s, m in zip(csv["neighborhood"], csv["rank_by_share"], csv["rank_by_places"])}
    shape = hood.set_index("name").geometry.intersection(austin)
    names = list(t.index) + sorted(small.index)
    hoods = []
    for n in names:
        b, r = shape[n].bounds, t.loc[n] if n in t.index else None
        c = shapely.maximum_inscribed_circle(shape[n].simplify(30)).coords[0]
        box = [round((b[0] - x0) / 10), round((y1 - b[3]) / 10), round((b[2] - x0) / 10), round((y1 - b[1]) / 10)]
        hoods.append({"n": n, "p": path(shape[n]), "b": box, "c": [round((c[0] - x0) / 10), round((y1 - c[1]) / 10)],
                      **({} if r is None else {"r": order[n], "v": [int(r["residents"]), *(-1 if np.isnan(v) else round(v) for v in r.iloc[1:3]), *(round(v, 1) if v < 10 else round(v) for v in r.iloc[3:10]), *(round(v) for v in r.iloc[10:])]})})

    # ---- hexagons: the average over the residents of the blocks inside
    size = HEX_M / np.sqrt(3) / 10                                     # center to corner, in map units of 10 m
    q, r = hexes((k.geometry.x.to_numpy() - x0) / 10, (y1 - k.geometry.y.to_numpy()) / 10, size)
    key = pd.Series([f"{i},{j}" for i, j in zip(q, r)])
    h = mean_by(key, np.c_[k["now"], k["soon"], near, now, soon, k["many"], k["many_soon"], k["rated"]], pop)
    big = pd.Series(pop).groupby(key.to_numpy()).idxmax()              # the block with the most residents names the hexagon and is where its link starts
    rows = []
    for c, v in zip(h.index, h.to_numpy()):
        i = big[c]
        rows.append([*map(int, c.split(",")), *((round(v[0]), round(v[1])) if v[-1] >= 0.5 else (-1, -1)), names.index(k["hood"][i]) if k["hood"][i] else -1,
                     round(lonlat[i][1], 4), round(lonlat[i][0], 4), *(int(round(x)) for x in v[2:-1])])
    part = lambda m: round(100 * pop[m].sum() / pop.sum())  # noqa: E731
    bands = [part(~k["rated"]), *(part(k["rated"] & (k["now"] >= a) & (k["now"] < a + 20 + (a == 80))) for a in range(0, 100, 20))]     # first, those with no score
    data = {"w": base["w"], "h": base["h"], "city": base["city"], "lake": base["lake"], "fw": base["fw"], "at": base["at"], "size": round(size, 4),
            "mean": [round(np.average(k[c], weights=pop)) for c in ("now", "soon", "many", "many_soon")], "bands": bands, "hoods": hoods, "hex": rows}
    OUT.mkdir(exist_ok=True)
    (OUT / "data.js").write_text("const B=" + json.dumps(data, separators=(",", ":")) + ";\n")

    # ---- the numbers in the page's text, and how much the ranking depends on the method
    print(f"{len(k):,} blocks, {pop.sum():,.0f} residents, {len(rows):,} hexagons, {len(t)} neighborhoods; data.js {(OUT / 'data.js').stat().st_size / 1e3:.0f} KB")
    print(f"average {np.average(k['now'], weights=pop):.1f}% today, {np.average(k['soon'], weights=pop):.1f}% once construction is done; percent of residents with no score, then by band of 20: {bands}")
    print("no share:", ", ".join(f"{n} ({int(r.residents):,})" for n, r in t[t["calm_share_today"].isna()].iterrows()), "\nnot ranked:", ", ".join(f"{n} ({int(r.residents):,})" for n, r in small.iterrows()))
    print(csv.head(20).to_string(index=False))
    gain = (t["calm_share_after_construction"] - t["calm_share_today"]).sort_values(ascending=False)
    print("\nby places score:\n" + csv.sort_values("rank_by_places").head(20).iloc[:, [0, 1, 2, 3, 4, -2, -1]].to_string(index=False))
    print("most to gain from construction:", gain.head(6).round(0).to_dict())
    if "--check" not in sys.argv:
        return
    t = t.dropna(subset=["calm_share_today"])
    top = set(t.index[:15])
    tests = {"places score": k["many"].to_numpy()}
    for mi in (1, 2, 5):
        n2, c2, _ = score_blocks(lonlat, mi).transpose(1, 0, 2)
        tests[f"{mi} mile rides"] = share(c2, n2)
    for what, v in tests.items():
        s = mean_by(k["hood"], v[:, None], pop)[0].reindex(t.index)
        print(f"top 15 by {what}: {len(top & set(s.nlargest(15).index))} the same, rank correlation {s.corr(t['calm_share_today'], method='spearman'):.2f}; new: {sorted(set(s.nlargest(15).index) - top)}")


if __name__ == "__main__":
    main()
