"""Two questions every Neighborhood Bikeway on the list has to answer, added after a resident's review.

1. Is there already a protected lane or path beside it? We count a protected lane as just as pleasant as a calmed street and score the route again.
   A route that only moves riders from one good street to another loses most of its benefit. ``keeps`` is the share that is left.
2. Could the City really turn cars away? Every block that riders share, or ride on paint alone, beside more than 3,000 cars a day needs either
   its own protected lane, or a way round for drivers: a local street (City street level 1), or a bigger street within a quarter mile that runs the same way.

    python -m atx_bike.greenways.checks          # about a minute with four processors; writes research/greenways/route_checks.csv
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from atx_bike.greenways import choose as ch
from atx_bike.greenways import network as gn

OUT = Path("research/greenways/route_checks.csv")
DROPPED = Path("research/greenways/dropped_routes.geojson")
KEEPS = 0.6               # a route must keep at least this share of its benefit. Grover keeps half; the next lowest, Live Oak and Wilson, two thirds


def routes() -> gpd.GeoDataFrame:
    return pd.concat([gpd.read_file(ch.FINAL).assign(listed=True), gpd.read_file(DROPPED).assign(listed=False)], ignore_index=True).sort_values("order")


def beside_protected(f) -> np.ndarray:
    """Share of each route's benefit that is left when a protected lane counts as just as good as a calmed street."""
    from scipy.spatial import cKDTree
    got = []
    for m in (ch.model(0.25, 11), ch.strict(ch.model(0.25, 11), paint=False)):
        p = m.n.piece.reset_index(drop=True)
        tree, base = cKDTree(m.n.cross[["x", "y"]].to_numpy()), m.score()["surplus_km"]
        row = []
        for r in f.itertuples():
            pc = np.flatnonzero(p["edge_id"].astype(str).isin((r.streets_built or "").split()) | (p["link_id"].isin((r.links_built or "").split()) & (p["kind"] == gn.LINK)))
            xy = [[float(v) for v in q.split(",")] for q in (r.signals_built or "").split()]
            row.append(m.score(pc, np.unique(tree.query(xy)[1]) if xy else None)["surplus_km"] - base)
        got.append(np.array(row))
    return got[1] / got[0]


def busy_blocks(f) -> list[list[dict]]:
    """For each route, the streets that carry more than 3,000 cars a day with no protected lane, and how far drivers are from a bigger street."""
    e = gpd.read_parquet("data/outputs/prioritization/austin_master_edges_with_moped.parquet").drop_duplicates("edge_id").reset_index(drop=True)
    cars = pd.read_parquet(ch.OUT / "quiet_edges.parquet").drop_duplicates("edge_id").set_index("edge_id")["adt_est"].reindex(e["edge_id"]).to_numpy()
    hw, fac = e["highway"].map(str), e["facility_built_today"].map(str)
    mid = shapely.line_interpolate_point(e.geometry.to_numpy(), 0.5, normalized=True)
    street = hw.isin(["residential", "unclassified", "living_street", "tertiary", "secondary", "primary"]).to_numpy() & (fac != "separated").to_numpy() & (cars > gn.STUCK_CARS)
    out = []
    for g in f.to_crs(e.crs).geometry:
        on = np.flatnonzero(street & (shapely.distance(mid, g) < 6))
        rows = []
        if len(on):
            far, who = gn.way_round(e, on)
            d = pd.DataFrame({"s": e["name"].map(str)[on], "m": e["length_m"][on], "cars": cars[on], "level": e["asmp_street_level"][on].fillna(1), "far": far, "who": who, "paint": fac[on].isin(["bike_lane", "buffered_lane"])})
            for s, q in d.groupby("s", sort=False):
                if q["m"].sum() > 60:
                    w = np.average(np.minimum(q["far"], 1600), weights=q["m"])
                    rows.append(dict(street=s, feet=int(round(q["m"].sum() / 0.3048, -1)), cars=int(round(q["cars"].max(), -2)), level=int(q["level"].max()), paint=bool(q["paint"].mean() > 0.5),
                                     bigger_street=q.sort_values("m")["who"].iloc[-1], bigger_street_feet=int(round(w / 0.3048, -2)), way_round=bool(q["level"].max() < 2 or w <= gn.WAY_ROUND_M)))
        out.append(rows)
    return out


def main() -> None:
    f = routes()
    keeps, busy = beside_protected(f), busy_blocks(f)
    with OUT.open("w", newline="", encoding="utf-8") as h:
        w = csv.writer(h)
        w.writerow(["order", "name", "listed", "keeps_beside_protected_lanes", "passes", "busy_blocks_without_a_way_round", "busy_blocks"])
        for r, k, b in zip(f.itertuples(), keeps, busy):
            stuck = [x for x in b if not x["way_round"]]
            w.writerow([r.order, r.name, r.listed, round(float(k), 2), bool(k >= KEEPS), "; ".join(f"{x['street']} ({x['cars']:,} cars, {x['feet']:,} ft)" for x in stuck), json.dumps(b)])
            print(f"{r.order:2d} {r.name:30s} keeps {k:.0%}  no way round: {[(x['street'], x['cars'], x['feet'], 'paint' if x['paint'] else 'shared') for x in stuck]}")


if __name__ == "__main__":
    main()
