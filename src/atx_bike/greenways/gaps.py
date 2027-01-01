"""Where every street gap on the gap map stands in the spending plan, and why.

The gap map ranks 1,219 fast streets by need, with no prices. The spending plan adds prices and asks what each dollar
opens up. This lines the two up: each gap is on the list (and how far down), already being built, held back for light
rail or I-35, outside the Bike Plan, or left out. For the ones left out it works out the reason, by building each one
on top of the first $15M and measuring what it adds:

  cost      it would earn a place in the first $40M at a quick-build price, but not at its real price
  little    even at a quick-build price it adds too little on its own

    for k in 0 1 2 3; do python -m atx_bike.greenways.gaps measure $k 4 & done; wait
    python -m atx_bike.greenways.gaps write                  # writes research/gap_status.csv
"""

from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from atx_bike.config import load_config
from atx_bike.greenways import choose as ch
from atx_bike.greenways import search as se
from atx_bike.greenways import together as tg
from atx_bike.packages import corrections as cr

OUT = "research/gap_status.csv"
FIRST, SECOND = 15.0, 40.0          # $M
QUICK = 0.6                         # $M a mile for posts, curb or a road diet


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
    why = pd.read_parquet(cfg.outputs_dir / "packages" / "buildability" / "units_buildability.parquet")["treatment_reason"]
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
        elif left.index.map(u["label"]).isin(list(cr.OFF_MENU)).any() if len(left) else False:
            row["status"] = "bridge"
        elif (left["plan_share"] < 0.5).all():
            row["status"] = "noplan"
        rows.append(row)
    return pd.DataFrame(rows)


def cuts() -> float:
    """Benefit per $M of the last projects to get into the first $40M."""
    r = pd.read_csv(tg.OUT)
    return float(r.loc[r["running_cost_musd"].between(SECOND - 5, SECOND), "benefit"].sum() / r.loc[r["running_cost_musd"].between(SECOND - 5, SECOND), "cost_musd"].sum())


def measure(part: int, parts: int) -> None:
    """What each left-out gap adds on top of the first $15M, on every trip that could reach it."""
    q = table().query("status == ''").iloc[part::parts]
    m = ch.model()
    d, r = tg.projects(m), pd.read_parquet(ch.OUT / "together" / "final.parquet")
    T = tg.Together(m, d)
    on = np.zeros(len(d), bool)
    on[r.loc[r["spend"] <= FIRST * 1e6 + 1, "project"]] = True
    T.build(on)
    P, _ = cr.load(keep_rail=True)
    xy, t, g = m.n.node_xy, m.t, m.n.piece.geometry
    base, _ = T.routes(np.arange(len(t.a)))
    pc = np.where(T.np_ > 0, np.minimum(m.now, m.then), m.now)
    cc = np.where(T.nc_ > 0, 0.0, m.cnow)
    share = t.w * (t.kind == 0) / t.w[t.kind == 0].sum()
    rows = []
    for x in q.itertuples():
        p = np.unique(m.n.edge_piece[P.edge_id[np.isin(P.edge_unit, [int(i) for i in x.units.split()])]])
        p = p[p >= 0]
        row = {"segment_id": x.segment_id, "adds": 0.0, "commuters": 0.0}
        if len(p):
            b = g.iloc[p].total_bounds
            mid, half = np.array([(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]), np.hypot(b[2] - b[0], b[3] - b[1]) / 2
            i = np.flatnonzero(np.hypot(*(xy[t.a] - mid).T) + np.hypot(*(xy[t.b] - mid).T) <= se.WORTH * t.direct + 2 * half)
            if len(i):
                src, first = np.unique(t.a[i], return_index=True)
                sub = se.Trips(t.a[i], t.b[i], t.w[i], t.kind[i], t.direct[i], src, np.append(first, len(i)).astype(np.int64))
                then = pc.copy()
                then[p] = np.minimum(pc[p], m.then[p])
                c, _, _ = m._run(then, cc, t=sub)
                easy = lambda z: z <= 1.3 * t.direct[i]
                row |= {"adds": float((T.worth(i, c) - T.worth(i, base[i])).sum()), "commuters": float((share[i] * (easy(c) & ~easy(base[i]))).sum() * tg.COMMUTERS)}
        rows.append(row)
    pd.DataFrame(rows).to_parquet(ch.OUT / "together" / f"gaps_{part}.parquet")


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
    else:
        raise SystemExit(__doc__)
