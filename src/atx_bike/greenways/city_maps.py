"""Two checks of our projects against maps the City and State already have.

``frontage``  Streets that are freeway frontage roads, whatever their name: East Anderson beside US 183, East Koenig beside US 290.
              They belong to TxDOT, which plans them along with the freeway, so the spending plan leaves them out. A block counts
              when it is a state road for most of its length and runs beside a freeway's main lanes for most of its length.
``aaa``       How much of a project is on the City's map of its All Ages and Abilities (AAA) bike network. The City picks projects
              from that map, so a good project that is missing from it is easy to pass over.

    python -m atx_bike.greenways.city_maps             # writes research/off_aaa_map.csv, after the list and the high-cost projects
    python -m atx_bike.greenways.city_maps south5th    # what South 1st still adds once South 5th is built
"""

from __future__ import annotations

import sys
from functools import cache

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from atx_bike.config import load_config
from atx_bike.packages import corrections as cr

OUT = "research/off_aaa_map.csv"
BESIDE = 100.0                 # m from the middle of the street to a freeway lane
MATCH = 22.0                   # m between a street and the City's line for it
STEP = 20.0                    # m between the points checked along a street
TURN = 25.0                    # degrees: closer than this runs the same way
AAA = ("aaa_moped_lines.parquet", "aaa_unfunded_priority_2026.parquet")      # the City's AAA project tracker, and its May 2026 map of AAA streets without money


def along(lines, other, reach: float) -> tuple[np.ndarray, np.ndarray]:
    """Points every ``STEP`` m along ``lines``: which line each is on, and whether any of ``other`` runs the same way within ``reach``."""
    lines = np.asarray(lines, object)
    size = shapely.length(lines)
    n = np.maximum(np.round(size / STEP).astype(int), 1)
    i = np.repeat(np.arange(len(lines)), n)
    at = (np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n) + 0.5) * (size / n)[i]
    a, b = (shapely.get_coordinates(shapely.line_interpolate_point(lines[i], np.clip(at + d, 0, size[i]))) for d in (-5, 5))
    way = np.degrees(np.arctan2(*(b - a).T[::-1]))
    xy, k = shapely.get_coordinates(shapely.get_parts(np.asarray(other, object)), return_index=True)
    k = np.flatnonzero((k[1:] == k[:-1]) & (np.hypot(*(xy[1:] - xy[:-1]).T) > 0.5))
    tree, theirs = shapely.STRtree(shapely.linestrings(np.stack([xy[k], xy[k + 1]], axis=1))), np.degrees(np.arctan2(*(xy[k + 1] - xy[k]).T[::-1]))
    p, q = tree.query(shapely.points((a + b) / 2), predicate="dwithin", distance=reach)
    gap = np.abs(way[p] - theirs[q]) % 180
    hit = np.zeros(len(i), bool)
    hit[p[np.minimum(gap, 180 - gap) < TURN]] = True
    return i, hit


def share(lines, other, reach: float = MATCH) -> float:
    """The share of ``lines``' length that ``other`` also runs along."""
    return float(along(lines, other, reach)[1].mean())


@cache
def network():
    return cr.load(keep_rail=True)[0]


@cache
def frontage() -> frozenset[int]:
    """Blocks (``units``) that are freeway frontage roads."""
    cfg = load_config()
    P = network()
    e = gpd.read_parquet(cfg.processed_dir / "austin_network_edges.parquet", columns=["edge_id", "highway", "geometry"]).to_crs(cfg.metric_crs)
    fast = e.loc[e["highway"].astype(str) == "motorway", "geometry"]
    has = np.flatnonzero((P.edge_unit >= 0) & (P.units["txdot_share"].to_numpy()[P.edge_unit] >= 0.5))
    i, hit = along(e.set_index("edge_id").loc[P.edge_id[has], "geometry"], fast, BESIDE)
    beside = pd.Series(hit).groupby(P.edge_unit[has][i]).mean()
    return frozenset(beside.index[beside >= 0.5].tolist())


def is_frontage(units) -> bool:
    """Whether most of a project is frontage road, by length."""
    mi = network().units["miles"].reindex(list(units))
    return bool(mi[mi.index.isin(frontage())].sum() >= 0.5 * mi.sum())


def aaa_lines():
    cfg = load_config()
    return np.concatenate([gpd.read_parquet(cfg.raw_dir / "coa" / f).to_crs(cfg.metric_crs).geometry.to_numpy() for f in AAA])


def off_aaa() -> pd.DataFrame:
    """Projects on our list, and the high-cost ones, that are mostly missing from the City's AAA map. ``show`` opens one on the spending map."""
    cfg = load_config()
    P = network()
    g = gpd.read_parquet(cfg.processed_dir / "austin_network_edges.parquet", columns=["edge_id", "geometry"]).to_crs(cfg.metric_crs).set_index("edge_id").loc[P.edge_id].geometry.to_numpy()
    of = lambda u: g[np.isin(P.edge_unit, [int(x) for x in str(u).split()])]
    route = gpd.read_file("research/greenways/routes.geojson").to_crs(cfg.metric_crs).set_index("name").geometry
    city, rows = aaa_lines(), []
    for r in pd.read_csv("research/one_list.csv", keep_default_na=False).to_dict("records"):
        line = of(r["units"]) if r["kind"] == "protected lane" else shapely.get_parts(route[r["name"]])
        rows.append({"kind": r["kind"], "rank": r["rank"], "street": r["name"]} | {k: r[k] for k in ("from", "to", "miles", "cost_musd", "running_cost_musd", "more_easy_commuters")} | {"on_aaa_map": share(line, city), "state_road_share": r["state_road_share"] or 0, "show": f"p{r['rank']}"})
    for r in pd.read_csv("research/high_cost_projects.csv", keep_default_na=False).to_dict("records"):
        rows.append({"kind": "high cost", "rank": "", "street": r["street"], "from": r["from"], "to": r["to"], "miles": r["miles"], "cost_musd": r["cost_musd"], "running_cost_musd": "",
                     "more_easy_commuters": r["commuters"], "on_aaa_map": share(of(r["units"]), city),
                     "state_road_share": round(float(np.average(P.units.loc[(u := [int(x) for x in r["units"].split()]), "txdot_share"], weights=P.units.loc[u, "miles"])), 2), "show": r["segments"].split()[0]})
    d = pd.DataFrame(rows)
    return d[d["on_aaa_map"] < 0.5].round({"on_aaa_map": 2})


def beside_south_5th() -> dict[str, int]:
    """Commuters South 1st (Riverside to Live Oak) adds after everything ranked above it, without and with South 5th built first."""
    from atx_bike.greenways import together as tg

    m = tg.model()
    d = tg.projects(m)
    T, every = tg.Together(m, d), np.arange(len(m.t.a))
    r = pd.read_csv("research/one_list.csv", keep_default_na=False)
    n = int(r.loc[(r["name"] == "S 1st St") & (r["from"] == "W Riverside Dr"), "rank"].iloc[0])
    key = lambda q: list(zip(q["name"], q["from"], q["to"]))
    first = np.isin(np.arange(len(d)), [key(d).index(k) for k in key(r[r["rank"] < n])])
    s1, s5 = key(d).index(key(r[r["rank"] == n])[0]), int(np.flatnonzero(d["name"] == "South 5th")[0])
    w, out = m.t.w * (m.t.kind == 0) / m.t.w[m.t.kind == 0].sum() * tg.COMMUTERS, {}
    for what, more in (("without South 5th", []), ("with South 5th", [s5])):
        got = []
        for last in ([], [s1]):
            T.build(first | np.isin(np.arange(len(d)), more + last))
            got.append(w[T.routes(every)[0] <= 1.3 * m.t.direct].sum())
        out[what] = round(got[1] - got[0])
    return out


if __name__ == "__main__":
    if sys.argv[1:] == ["south5th"]:
        print(beside_south_5th())
    else:
        t = off_aaa()
        t.to_csv(OUT, index=False)
        print(t.to_string())
