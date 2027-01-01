"""Score the $40M list a second way, with different code, on the site's own network files.

    PYTHONPATH=src python -m atx_bike.packages.recheck

``opt_final`` chose the list with its own fast trip counter. This routes the same short commutes with SciPy on the network
bundle the site uses, so a mistake in one should not repeat in the other. Only finished work and work under construction
counts as done (``baseline``). The tiny map links that ``corrections`` opens stay shut here. Takes about a minute.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import shapely
from joblib import Parallel, delayed
from scipy.sparse.csgraph import dijkstra

from atx_bike.config import load_config
from atx_bike.network.graphs import calm_edges, load_network_bundle
from atx_bike.packages import corrections as cr
from atx_bike.packages.baseline import underway_edges
from atx_bike.spatial import load_austin_boundary

BUDGETS = (5, 10, 15, 25, 40)


def main() -> None:
    cfg = load_config()
    net = load_network_bundle(cfg)
    e = net.edges
    master = pd.read_parquet(cfg.outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet")
    master = master.drop_duplicates("edge_id").set_index("edge_id").loc[e["edge_id"]]
    e["lts_built_today"] = master["lts_built_today"].to_numpy()
    e["lts_underway"] = underway_edges(cfg)["lts_underway"].loc[e["edge_id"]].to_numpy()
    stages = {"Today": "lts_built_today", "Construction finished": "lts_underway"}
    calm = {name: calm_edges(e, col).to_numpy() for name, col in stages.items()}
    start = calm["Construction finished"]

    # which list stretch, if any, each street piece belongs to
    P, _ = cr.load()
    todo = pd.read_csv("research/first_40M_list.csv")
    stretch = {int(u): i for i, s in enumerate(todo["units"]) for u in str(s).split()}
    unit = pd.Series(P.edge_unit, index=P.edge_id)
    unit = e["edge_id"].map(unit[~unit.index.duplicated()])
    row = unit.map(stretch).fillna(-1).to_numpy(int)

    od = pd.read_parquet(cfg.processed_dir / "lodes_short_od_austin.parquet")
    od = od[od["euclid_m"] <= 4828.03]
    city = load_austin_boundary(cfg, include_limited_purpose=False).geometry.iloc[0]
    shapely.prepare(city)
    inside = [shapely.within(shapely.points(od[f"{k}_x"], od[f"{k}_y"]), city) for k in "hw"]
    od = od[inside[0] | inside[1]].copy()
    for k in "hw":
        od[k] = net.kdtree.query(od[[f"{k}_x", f"{k}_y"]].to_numpy())[1]
    od = od[od["h"] != od["w"]].groupby(["h", "w"], as_index=False)["total_jobs"].sum()
    src, at = np.unique(od["w"], return_inverse=True)
    home, jobs = od["h"].to_numpy(), od["total_jobs"].to_numpy(float)
    rows = [np.flatnonzero(at == i) for i in range(len(src))]

    def lengths(mask: np.ndarray) -> np.ndarray:
        mat, _ = net.build_csr_matrix(mask)
        out = np.full(len(od), np.inf)
        for s in range(0, len(src), 128):
            for i, d in enumerate(dijkstra(mat, directed=False, indices=src[s : s + 128], limit=12000), start=s):
                out[rows[i]] = d[home[rows[i]]]
        return out

    spent = todo["cost_musd"].cumsum().to_numpy()
    nets = {"direct": e["is_traversable_ideal"].to_numpy(bool), **calm}
    nets |= {f"First ${b}M": start | ((row >= 0) & (spent[row] <= b + 1e-6)) for b in BUDGETS}
    dist = dict(zip(nets, Parallel(n_jobs=2)(delayed(lengths)(m) for m in nets.values())))
    direct = dist.pop("direct")
    ok = (direct > 0) & (direct <= 10000)
    print(f"{jobs[ok].sum():,.0f} short commutes. With a calm route less than 30% longer than the direct one:")
    for name, d in dist.items():
        n = jobs[ok & (d < 1.3 * direct)].sum()
        print(f"  {name:22s}{n:8,.0f}  {100 * n / jobs[ok].sum():.1f}%")


if __name__ == "__main__":
    main()
