"""Where every street gap on the gap map stands in the spending plan, and why.

The gap map ranks 1,219 fast streets by need, with no prices. The spending plan adds prices and asks what each dollar
opens up. This lines the two up: each gap is on the list (and how far down), already being built, likely to have City
money already, held back for light rail or I-35, a freeway frontage road, outside the Bike Plan, or left out. For the ones left out it works out the
reason, by building each one on top of the funded City projects and the first $15M and measuring what it adds:

  cost      it would earn a place in the first $40M at a quick-build price, but not at its real price (alone, or as part of
            a longer project on the same street: see ``big``)
  little    even at a quick-build price it adds too little on its own

    for k in 0 1 2 3; do python -m atx_bike.greenways.gaps measure $k 4 & done; wait
    python -m atx_bike.greenways.gaps write                  # writes research/gap_status.csv
    python -m atx_bike.greenways.gaps big                    # writes research/high_cost_projects.csv, a few minutes

``big`` looks for the projects that only their price keeps off the list. A path behind the curb is rarely worth it one block
at a time, so it first joins the left-out gaps on one street into whole projects, then measures each project in one go.
"""

from __future__ import annotations

import re
import sys

import numpy as np
import pandas as pd

from atx_bike.config import load_config
from atx_bike.greenways import choose as ch
from atx_bike.greenways import city_maps as cm
from atx_bike.greenways import funded as fu
from atx_bike.greenways import search as se
from atx_bike.greenways import together as tg
from atx_bike.greenways.city_projects import HURT, hurt
from atx_bike.packages import corrections as cr

OUT, BIG = "research/gap_status.csv", "research/high_cost_projects.csv"
FIRST, SECOND = 15.0, 40.0          # $M
QUICK = 0.6                         # $M a mile for posts, curb or a road diet
HIGHWAY = 60                        # mph: a state road this fast is TxDOT's highway, not a street of ours
ENOUGH = 100                        # commuters a high-cost project must help to count as high impact
SAFETY = ("N Lamar Blvd",)          # stays on the high-cost list by choice even below the price cutoff, because so many people are killed or hurt on it
CITY_REBUILD = ("13232.005",)        # City projects that would rebuild the whole road with bike paths: Nuckols Crossing and E St Elmo. A bike-only path there makes no sense, so they are not high-cost projects of ours
JOIN_M = (60.0, 400.0)              # gaps this close on one street can be one project: touching, or with a short finished stretch between


def table() -> pd.DataFrame:
    """One row per gap, with everything but the reason a gap was left out."""
    cfg = load_config()
    s = pd.read_parquet(cfg.outputs_dir / "segment_grid" / "austin_street_segments_scored.parquet").sort_values("bike_first_prop_rank")
    P, c = cr.load(keep_rail=True)
    u = P.units.assign(cost=c["cost"], cls=c["treatment_class"], rail=cr.rebuilt(P.units))
    calm = np.bincount(P.edge_unit[P.edge_unit >= 0], (P.edge_miles * (P.edge_calm | P.edge_pipeline))[P.edge_unit >= 0], len(u))
    all_ = np.bincount(P.edge_unit[P.edge_unit >= 0], P.edge_miles[P.edge_unit >= 0], len(u))
    u["done"] = u["pipeline"].to_numpy(bool) | (calm > 0.85 * all_)
    one = pd.read_csv(tg.OUT, keep_default_na=False)
    place = {int(k): (r.rank, r.running_cost_musd) for r in one.itertuples() for k in str(r.units).split()}
    why = cr.reasons()
    by = {k: g for k, g in u[u["segment_id"].notna()].groupby("segment_id")}
    rows = []
    for r in s.itertuples():
        g = by[r.segment_id]
        left = g[~g["done"]]
        mine = [place[i] for i in left.index if i in place]
        row = {"gap_rank": int(r.bike_first_prop_rank), "segment_id": r.segment_id, "street": r.segment_label, "miles": round(float(r.corridor_miles), 2), "status": "", "list_place": "", "running_cost_musd": "",
               "cost_musd": round(float(left["cost"].sum()), 2), "treatment_class": int(left["cls"].max()) if len(left) else 0, "why_this_price": why.reindex(left.index).iloc[0] if len(left) else "",
               "units": " ".join(map(str, left.index))}
        if not len(left):
            row["status"] = "building"
        elif mine:
            n, run = min(mine)
            row |= {"status": "first" if run <= FIRST else "second" if run <= SECOND else "later", "list_place": n, "running_cost_musd": run}
        elif left["rail"].any():
            row["status"] = "rail"
        elif left.index.isin(list(fu.units())).any():
            row["status"] = "funded"
        elif left.index.map(u["label"]).isin(list(cr.OFF_MENU)).any() if len(left) else False:
            row["status"] = "bridge"
        elif (left["plan_share"] < 0.5).all():
            row["status"] = "noplan"
        elif cm.is_frontage(left.index):
            row["status"] = "frontage"
        rows.append(row)
    return pd.DataFrame(rows)


def cuts() -> float:
    """Benefit per $M of the last projects to get into the first $40M."""
    r = pd.read_csv(tg.OUT)
    return float(r.loc[r["running_cost_musd"].between(SECOND - 5, SECOND), "benefit"].sum() / r.loc[r["running_cost_musd"].between(SECOND - 5, SECOND), "cost_musd"].sum())


class Adds:
    """What a set of units adds on top of the first $15M, counted over every trip that could reach it."""

    def __init__(self, first: float = FIRST, funded: bool = True):
        self.m = m = tg.model(funded=funded)
        d = tg.projects(m)
        self.T = T = tg.Together(m, d)
        on = np.zeros(len(d), bool)
        if first:
            r = pd.read_parquet(ch.OUT / "together" / "final.parquet")
            on[r.loc[r["spend"] <= first * 1e6 + 1, "project"]] = True
        T.build(on)
        self.P, _ = cr.load(keep_rail=True)
        self.base, _ = T.routes(np.arange(len(m.t.a)))
        self.pc = np.where(T.np_ > 0, np.minimum(m.now, m.then), m.now)
        self.cc = np.where(T.nc_ > 0, 0.0, m.cnow)
        self.share = m.t.w * (m.t.kind == 0) / m.t.w[m.t.kind == 0].sum()

    def __call__(self, units) -> tuple[float, float]:
        """Benefit, and commuters who get an easy ride."""
        m, t, T, xy = self.m, self.m.t, self.T, self.m.n.node_xy
        p = np.unique(m.n.edge_piece[self.P.edge_id[np.isin(self.P.edge_unit, units)]])
        p = p[p >= 0]
        if not len(p):
            return 0.0, 0.0
        b = m.n.piece.geometry.iloc[p].total_bounds
        mid, half = np.array([(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]), np.hypot(b[2] - b[0], b[3] - b[1]) / 2
        i = np.flatnonzero(np.hypot(*(xy[t.a] - mid).T) + np.hypot(*(xy[t.b] - mid).T) <= se.WORTH * t.direct + 2 * half)
        if not len(i):
            return 0.0, 0.0
        src, first = np.unique(t.a[i], return_index=True)
        sub = se.Trips(t.a[i], t.b[i], t.w[i], t.kind[i], t.direct[i], src, np.append(first, len(i)).astype(np.int64))
        then = self.pc.copy()
        then[p] = np.minimum(self.pc[p], m.then[p])
        c, _, _ = m._run(then, self.cc, t=sub)
        easy = lambda z: z <= 1.3 * t.direct[i]
        return float((T.worth(i, c) - T.worth(i, self.base[i])).sum()), float((self.share[i] * (easy(c) & ~easy(self.base[i]))).sum() * tg.COMMUTERS)


def measure(part: int, parts: int) -> None:
    """What each left-out gap adds on its own."""
    q = table().query("status == ''").iloc[part::parts]
    f = Adds()
    rows = [dict(zip(("segment_id", "adds", "commuters"), (x.segment_id, *f([int(i) for i in x.units.split()])))) for x in q.itertuples()]
    pd.DataFrame(rows).to_parquet(ch.OUT / "together" / f"gaps_{part}.parquet")


def plain(name: str) -> str:
    """A street name without its direction and type: East Oltorf Street and West Oltorf Street are both Oltorf."""
    return re.sub(r"^(North|South|East|West|N|S|E|W) | (Street|Road|Lane|Drive|Boulevard|Avenue|St|Rd|Ln|Dr|Blvd|Ave)$", "", name)


def main_reason(P, why: pd.Series, units) -> str:
    """The reason that holds for most of a project's length, with the traffic count of its middle mile."""
    d = pd.DataFrame({"w": why.loc[units], "mi": P.units.loc[units, "miles"]})
    d["kind"] = np.select([d["w"].str.contains(t) for t in ("mph is too fast", "too narrow", "no traffic count", "over the lane-removal cap")], ["fast", "narrow", "count", "busy"], "over")
    d = d[d["kind"] == d.groupby("kind")["mi"].sum().idxmax()]
    d["n"] = pd.to_numeric(d["w"].str.extract(r"([\d,]+) vehicles")[0].str.replace(",", "")).fillna(0)
    d = d.sort_values("n")
    return d["w"].iloc[int((d["mi"].cumsum() >= d["mi"].sum() / 2).argmax())]


def far_ends(g, line, called, main) -> tuple[str, str]:
    """Cross streets at the two far ends of a project, west to east or north to south. A main street a little further on beats a side street."""
    import shapely

    p = shapely.get_coordinates(g)
    c = p - p.mean(0)
    along = c @ np.linalg.svd(c, full_matrices=False)[2][0]
    own = {plain(s) for s in called[shapely.dwithin(line, g, 1.0) & (shapely.length(shapely.intersection(line, g.buffer(5))) > 0.8 * shapely.length(line))]}
    street = ~np.isin([plain(s) for s in called], [*own, "None", "nan", ""]) & ~np.array([bool(re.search("Path|Trail|Ramp|Turnaround|Bridge", s)) for s in called])
    out = []
    for k in (along.argmin(), along.argmax()):
        d = shapely.distance(line, shapely.Point(p[k]))
        d = np.where(street & (d < 400), d - 250 * main, np.inf)
        name = called[d.argmin()] if d.min() < np.inf else ""
        for a, b in (("Interstate 35", "I-35"), ("Mopac", "MoPac"), ("Research B", "US 183"), ("Ed Bluestein", "US 183"), ("Martin Luther King", "MLK Blvd"), ("Ranch Road 2222", "RM 2222")):
            name = b if a in name else name
        out.append((p[k], name))
    return tuple(w for _, w in sorted(out, key=lambda x: x[0][0] if np.ptp(p[:, 0]) > np.ptp(p[:, 1]) else -x[0][1]))


def big() -> pd.DataFrame:
    """Left-out projects that help many people and would make the first $40M at a quick-build price. Not TxDOT's highways, like East Parmer at 65 mph.
    Streets in ``SAFETY`` stay even if they miss the cutoff, marked in ``kept_for``."""
    import geopandas as gpd
    import shapely

    cfg = load_config()
    q = pd.read_csv(OUT, keep_default_na=False, na_values={"commuters": [""]})
    q = q[q["status"].isin(["cost", "little"]) & (q["treatment_class"] == 6)]
    city = {u for r in fu.left() if set(r["city_numbers"].split()) & set(CITY_REBUILD) for u in r["units"].split()}
    q = q[[not city & set(str(u).split()) for u in q["units"]]]
    f = Adds()
    e = gpd.read_parquet(cfg.processed_dir / "austin_network_edges.parquet", columns=["edge_id", "name", "highway", "geometry"]).to_crs(cfg.metric_crs).set_index("edge_id").loc[f.P.edge_id]
    line, called, main = e.geometry.to_numpy(), e["name"].map(str).to_numpy(), e["highway"].astype(str).str.contains("trunk|primary|secondary|tertiary").to_numpy()
    units = {r.Index: [int(i) for i in str(r.units).split()] for r in q.itertuples()}
    highway = (f.P.units["txdot_share"] >= 0.5) & (f.P.units["speed_mph"] >= HIGHWAY)
    shape = {k: shapely.union_all(line[np.isin(f.P.edge_unit, u)]) for k, u in units.items()}
    name = q["street"].str.replace(r" \(.*", "", regex=True)
    w = cr.reasons()
    sets = set()
    for near in JOIN_M:
        g = pd.Series(q.index, q.index)
        for _, i in name.groupby(name).groups.items():
            for a in i:
                for b in i:
                    if a < b and shape[a].distance(shape[b]) < near:
                        g[g == g[a]] = g[b]
        sets |= {tuple(sorted(i)) for i in q.groupby(g).groups.values()}
    cut, rows = cuts(), []
    for i in sets:
        x = q.loc[list(i)]
        mi, cost = x["miles"].sum(), x["cost_musd"].astype(float).sum()
        # nothing adds more than about three times what its parts add one by one, so skip the hopeless ones
        if x["commuters"].sum() < ENOUGH / 3 or highway[[u for k in i for u in units[k]]].mean() >= 0.5:
            continue
        adds, com = f([u for k in i for u in units[k]])
        rows.append({"street": name[i[0]], "miles": round(mi, 2), "cost_musd": round(cost, 2), "adds": round(adds, 1), "commuters": round(com), "adds_per_musd": round(adds / cost), "adds_per_musd_quick": round(adds / (QUICK * mi)),
                     "best_gap_rank": int(x["gap_rank"].min()), "why_this_price": main_reason(f.P, w, [u for k in i for u in units[k]]), "segments": " ".join(x["segment_id"]), "units": " ".join(str(u) for k in i for u in units[k]), "i": i})
    every = pd.DataFrame(rows).sort_values("commuters", ascending=False)
    keep, used = [], set()
    for r in every[(every["commuters"] >= ENOUGH) & ((every["adds_per_musd_quick"] >= cut) | every["street"].isin(SAFETY))].itertuples():
        if not used & set(r.i):
            keep.append(r.Index)
            used |= set(r.i)
    d = every.loc[keep].reset_index(drop=True)
    ends = [far_ends(shapely.union_all([shape[k] for k in i]), line, called, main) for i in d["i"]]
    d.insert(1, "from", [a for a, _ in ends])
    d.insert(2, "to", [b for _, b in ends])
    along = [shapely.union_all([shape[k] for k in i]) for i in d["i"]]
    d["killed_or_seriously_hurt"], d["killed"] = hurt(along), hurt(along, [c for c in HURT if c.endswith("death_count")])
    d["kept_for"] = np.where(d["adds_per_musd_quick"] < cut, "safety", "")
    d.drop(columns="i").to_csv(BIG, index=False)
    every_gap = pd.read_csv(OUT, keep_default_na=False, na_values={"commuters": [""]})
    every_gap.loc[every_gap["segment_id"].isin(" ".join(d["segments"]).split()), "status"] = "cost"          # as part of the whole project
    every_gap.to_csv(OUT, index=False)
    print(f"cut {cut:.0f} per $M; {len(every)} projects measured, {len(d)} kept")
    print(every.drop(columns=["i", "units", "why_this_price"]).assign(segments=every["segments"].str.len() // 9 + 1).head(40).to_string())
    print(d.drop(columns=["i", "units"]).to_string())
    return d


def write() -> pd.DataFrame:
    q = table()
    m = pd.concat([pd.read_parquet(f) for f in sorted((ch.OUT / "together").glob("gaps_*.parquet"))]).set_index("segment_id")
    q = q.join(m, on="segment_id")
    cut = cuts()
    q["adds_per_musd"] = q["adds"] / q["cost_musd"].clip(lower=0.01)
    q["adds_per_musd_quick"] = q["adds"] / (QUICK * q["miles"]).clip(lower=0.01)
    left = q["status"] == ""
    assert q.loc[left, "adds"].notna().all(), "measure every part first"
    q.loc[left, "status"] = np.where(q.loc[left, "adds_per_musd"] >= cut, "missed", np.where((q.loc[left, "adds_per_musd_quick"] >= cut) & (q.loc[left, "treatment_class"] == 6), "cost", "little"))
    q = q.round({"adds": 1, "commuters": 0, "adds_per_musd": 0, "adds_per_musd_quick": 0})
    q.to_csv(OUT, index=False)
    print(f"last projects into the first ${SECOND:.0f}M add {cut:.0f} per $M")
    for n in (100, 300, len(q)):
        print(n, q[q["gap_rank"] <= n]["status"].value_counts().to_dict())
    return q


if __name__ == "__main__":
    if sys.argv[1:2] == ["measure"]:
        measure(int(sys.argv[2]), int(sys.argv[3]))
    elif sys.argv[1:] == ["write"]:
        write()
    elif sys.argv[1:] == ["big"]:
        big()
    else:
        raise SystemExit(__doc__)
