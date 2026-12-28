"""The package problem: street network, buildable units, and trips, in one place that every method shares.

A **unit** is something a city could build in one go: about a third of a mile of one high-stress street.
Every high-stress street edge in the network belongs to exactly one unit, whether or not it is in the Bike
Plan, so methods can be compared on equal terms with the plan itself. The 1,294 ranked segments keep their
ids; the rest (frontage roads, highways without separate facilities, links, unnamed pieces) are cut the same
way and labeled ``other``.

A **trip** is unlocked when its calm route is less than 30% longer than the direct street route, the same
rule as the published "direct low-stress" share.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components

from atx_bike.config import StudyConfig, load_config
from atx_bike.network.graphs import calm_edges, load_network_bundle
from atx_bike.packages.baseline import underway_edges
from atx_bike.packages.routing import trip_distances
from atx_bike.spatial import load_austin_boundary

DETOUR_MAX = 1.30
COMMUTE_MAX_M = 4828.03
UNIT_M = 500.0
N_THREADS = 4


@dataclass
class TripSet:
    """Trips grouped by start node; ``direct`` is the shortest distance on every non-freeway street."""

    src: np.ndarray
    dst: np.ndarray
    w: np.ndarray
    direct: np.ndarray
    src_nodes: np.ndarray
    src_ptr: np.ndarray
    fold: np.ndarray  # 0/1 random half, fixed seed: train on one half, test on the other

    @property
    def total(self) -> float:
        return float(self.w.sum())


@dataclass
class Problem:
    indptr: np.ndarray
    nbr: np.ndarray
    arc_edge: np.ndarray
    edge_id: np.ndarray
    edge_len: np.ndarray
    edge_miles: np.ndarray
    edge_calm: np.ndarray       # calm today
    edge_pipeline: np.ndarray   # not calm today, calm once construction now under way is finished (see ``baseline``)
    edge_plan: np.ndarray       # calm at full plan build-out
    edge_unit: np.ndarray       # unit index, -1 when calm today
    units: pd.DataFrame
    trips: dict[str, TripSet]
    node_xy: np.ndarray
    node_ids: np.ndarray
    cache: dict = field(default_factory=dict)

    def open_edges(self, built: np.ndarray | None, *, start: str = "pipeline") -> np.ndarray:
        """Edges a calm rider may use. ``start``: 'today' or 'pipeline' (construction now under way assumed finished)."""
        op = self.edge_calm.copy()
        if start == "pipeline":
            op |= self.edge_pipeline
        elif start != "today":
            raise ValueError(start)
        if built is not None:
            b = np.asarray(built)
            if b.dtype != bool:
                m = np.zeros(len(self.units), dtype=bool)
                m[b.astype(np.int64)] = True
                b = m
            has = self.edge_unit >= 0
            op[has] |= b[self.edge_unit[has]]
        return op

    def distances(self, name: str, edge_open: np.ndarray, *, cost: np.ndarray | None = None) -> np.ndarray:
        t = self.trips[name]
        return trip_distances(
            self.indptr, self.nbr, self.arc_edge, self.edge_len if cost is None else cost, edge_open,
            t.src_nodes, t.src_ptr, t.dst, t.direct * DETOUR_MAX, N_THREADS,
        )

    def unlocked(self, name: str, edge_open: np.ndarray) -> np.ndarray:
        """Boolean per trip pair: has a calm route under ``DETOUR_MAX`` times the direct one."""
        return self.distances(name, edge_open) < DETOUR_MAX * self.trips[name].direct


def _group(src, dst, w, direct) -> TripSet:
    o = np.lexsort((dst, src))
    src, dst, w, direct = src[o], dst[o], w[o], direct[o]
    nodes, first = np.unique(src, return_index=True)
    rng = np.random.default_rng(20261225)
    return TripSet(
        src=src, dst=dst, w=w, direct=direct, src_nodes=nodes.astype(np.int64),
        src_ptr=np.append(first, len(src)).astype(np.int64), fold=rng.integers(0, 2, len(src)).astype(np.int8),
    )


def _lodes_pairs(cfg, bundle, austin_geom, year: int) -> pd.DataFrame:
    """Commutes of 300 m to 3 miles touching Austin, snapped to nodes exactly as the published stage table does."""
    blk = gpd.read_parquet(cfg.raw_dir / "census" / "census_blocks_2020_austin.parquet").to_crs(cfg.metric_crs)
    c = blk.geometry.centroid
    xy = pd.DataFrame({"g": blk["GEOID20"].astype(str), "x": c.x.to_numpy(), "y": c.y.to_numpy()}).set_index("g")
    od = pd.read_parquet(cfg.raw_dir / "census" / f"lodes_od_{year}_austin.parquet")
    od = od[["h_geocode", "w_geocode", "total_jobs"]].astype({"h_geocode": str, "w_geocode": str})
    od = od.join(xy.add_prefix("h_"), on="h_geocode", how="inner").join(xy.add_prefix("w_"), on="w_geocode", how="inner")
    e = np.hypot(od["h_x"] - od["w_x"], od["h_y"] - od["w_y"])
    od = od[(e >= 300.0) & (e <= COMMUTE_MAX_M)]
    inside = shapely.contains_xy(austin_geom, od["h_x"], od["h_y"]) | shapely.contains_xy(austin_geom, od["w_x"], od["w_y"])
    od = od[inside]
    _, h = bundle.kdtree.query(od[["h_x", "h_y"]].to_numpy(), workers=-1)
    _, w = bundle.kdtree.query(od[["w_x", "w_y"]].to_numpy(), workers=-1)
    od = pd.DataFrame({"a": w, "b": h, "w": od["total_jobs"].to_numpy(float)})
    return od[od["a"] != od["b"]].groupby(["a", "b"], as_index=False)["w"].sum()


def _chunk(df: gpd.GeoDataFrame, key: np.ndarray, *, link_nodes: bool) -> np.ndarray:
    """Cut high-stress edges into ~``UNIT_M`` pieces per street (key), or per connected piece when unnamed."""
    out = np.full(len(df), -1, dtype=np.int64)
    cx, cy = df["mx"].to_numpy(), df["my"].to_numpy()
    u, v, mi = df["u"].to_numpy(), df["v"].to_numpy(), df["corridor_miles"].to_numpy()
    nxt = 0
    for idx in pd.Series(np.arange(len(df))).groupby(key).indices.values():
        # pieces of the same street that touch, or whose middles are within 150 m, belong together
        nodes, inv = np.unique(np.concatenate([u[idx], v[idx]]), return_inverse=True)
        k = len(idx)
        rows = np.concatenate([np.arange(k), np.arange(k)])
        cols = k + inv
        r2, c2 = [rows], [cols]
        if not link_nodes and k > 1:
            from scipy.spatial import cKDTree
            p = cKDTree(np.column_stack([cx[idx], cy[idx]])).query_pairs(150.0, output_type="ndarray")
            if len(p):
                r2.append(p[:, 0]); c2.append(p[:, 1])
        r2, c2 = np.concatenate(r2), np.concatenate(c2)
        n = k + len(nodes)
        _, lab = connected_components(csr_matrix((np.ones(len(r2)), (r2, c2)), shape=(n, n)), directed=False)
        for comp in np.unique(lab[:k]):
            m = idx[lab[:k] == comp]
            pts = np.column_stack([cx[m], cy[m]])
            pts = pts - pts.mean(axis=0)
            t = pts @ np.linalg.svd(pts, full_matrices=False)[2][0] if len(m) > 1 else np.zeros(1)
            nb = max(1, int(round(mi[m].sum() * 1609.344 / UNIT_M)))
            # equal-length cuts by cumulative mileage along the street's main axis
            o = np.argsort(t)
            cum = np.cumsum(mi[m][o]) - 0.5 * mi[m][o]
            b = np.minimum((cum / max(mi[m].sum(), 1e-9) * nb).astype(int), nb - 1)
            out[m[o]] = nxt + b
            nxt += nb
    return pd.factorize(out)[0]


def build_problem(cfg: StudyConfig) -> Problem:
    bundle = load_network_bundle(cfg)
    edges = gpd.read_parquet(cfg.outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet")
    edges = edges.to_crs(cfg.metric_crs).reset_index(drop=True)
    edges = edges[edges["is_traversable_ideal"]].reset_index(drop=True).join(underway_edges(cfg), on="edge_id")
    u = edges["u"].map(bundle.node_id_to_idx).to_numpy(np.int64)
    v = edges["v"].map(bundle.node_id_to_idx).to_numpy(np.int64)
    ok = u != v
    edges, u, v = edges[ok].reset_index(drop=True), u[ok], v[ok]
    m, n = len(edges), len(bundle.nodes)

    calm = calm_edges(edges, "lts_built_today").to_numpy()
    pipe = (~calm) & calm_edges(edges, "lts_underway").to_numpy()
    plan = calm_edges(edges, "lts_full_plan").to_numpy()

    # --- units ---
    from atx_bike.analysis.segment_grid_scorer import _canonical_corridor_key, _short_street

    seg_dir = cfg.outputs_dir / "segment_grid"
    emap = pd.read_parquet(seg_dir / "segment_edge_map.parquet").drop_duplicates("edge_id").set_index("edge_id")["segment_id"]
    hs = edges[~calm].copy()
    hs["row"] = np.flatnonzero(~calm)
    hs["pipe"] = pipe[~calm]
    hs["seg"] = hs["edge_id"].map(emap)
    c = hs.geometry.centroid
    hs["mx"], hs["my"] = c.x.to_numpy(), c.y.to_numpy()
    raw = hs["name"].fillna(hs["ctn_full_street_name"]).fillna(hs["coa_full_street_name"]).fillna(hs["ref"]).fillna("").astype(str)
    hs["street"] = raw.map(_short_street)
    ckey = raw.map(_canonical_corridor_key).astype(str)

    code = pd.Series("", index=hs.index)
    is_seg = hs["seg"].notna()
    code[is_seg] = "S|" + hs.loc[is_seg, "seg"].astype(str) + "|" + hs.loc[is_seg, "pipe"].astype(int).astype(str)
    named = (~is_seg) & (ckey.str.len() >= 2)
    for mask, link in ((named, False), ((~is_seg) & ~named, True)):
        if mask.any():
            sub = hs[mask]
            key = (sub["pipe"].astype(int).astype(str) + "|" + (ckey[mask] if not link else "")).to_numpy()
            code[mask] = ("N|" if not link else "U|") + pd.Series(_chunk(sub, key, link_nodes=link), index=sub.index).astype(str)
    hs["unit"], uniq = pd.factorize(code)

    def _mode(s):
        s = s.dropna()
        return s.mode().iloc[0] if len(s) else None

    hs["plan_mi"] = hs["corridor_miles"] * plan[hs["row"]]
    hs["fp_mi"] = hs["corridor_miles"] * hs["in_austin_fp"].astype(float)
    hs["tx_mi"] = hs["corridor_miles"] * (
        hs["ctn_maintenance_agency"].fillna("").astype(str).str.contains("TXDOT", case=False) | hs["txdot_hwy"].notna()
    )
    g = hs.groupby("unit")
    units = pd.DataFrame({
        "code": uniq, "segment_id": g["seg"].first(), "street": g["street"].agg(_mode),
        "miles": g["corridor_miles"].sum(), "length_m": g["length_m"].sum(), "n_edges": g.size(),
        "pipeline": g["pipe"].first(), "plan_share": g["plan_mi"].sum() / g["corridor_miles"].sum(),
        "austin_share": g["fp_mi"].sum() / g["corridor_miles"].sum(),
        "txdot_share": g["tx_mi"].sum() / g["corridor_miles"].sum(),
        "highway": g["highway"].agg(_mode), "speed_mph": g["effective_speed_mph"].median(),
        "lanes": g["effective_lanes"].median(), "aadt": g["aadt"].median(),
        "obs_mph": g["obs_allspeed"].median() if "obs_allspeed" in hs else np.nan,
        "facility_today": g["facility_built_today"].agg(_mode), "facility_plan": g["facility_full_plan"].agg(_mode),
        "project_name": g["moped_project_name"].agg(_mode), "active_project": g["active_project"].agg(_mode), "x": g["mx"].mean(), "y": g["my"].mean(),
    }).reset_index(drop=True)
    seg = pd.read_parquet(seg_dir / "austin_street_segments_scored.parquet").drop(columns="geometry").set_index("segment_id")
    for col in ("segment_label", "council_district", "plan_status", "bike_first_prop_rank", "bike_first_main_rank",
                "bike_first_prop_score", "bike_first_main_score", "zero_veh_share", "area_cycling_propensity"):
        units[col] = units["segment_id"].map(seg[col])
    cd = gpd.read_parquet(cfg.raw_dir / "coa" / "council_districts.parquet").to_crs(cfg.metric_crs)
    p = gpd.GeoDataFrame(geometry=gpd.points_from_xy(units["x"], units["y"]), crs=cfg.metric_crs)
    jd = gpd.sjoin(p, cd[["COUNCIL_DISTRICT", "geometry"]], how="left", predicate="within")
    jd = jd[~jd.index.duplicated()]["COUNCIL_DISTRICT"]
    units["council_district"] = pd.to_numeric(units["council_district"], errors="coerce").fillna(pd.to_numeric(jd, errors="coerce"))
    units["label"] = units["segment_label"].fillna(units["street"].replace("", None)).fillna("(unnamed link)")
    units["kind"] = np.where(units["segment_id"].notna(), "segment", np.where(units["code"].str.startswith("N"), "other named", "unnamed"))

    edge_unit = np.full(m, -1, dtype=np.int64)
    edge_unit[hs["row"].to_numpy()] = hs["unit"].to_numpy()

    # --- CSR over all arcs (parallel edges kept: they can belong to different units) ---
    a = np.concatenate([u, v]); b = np.concatenate([v, u]); e = np.concatenate([np.arange(m), np.arange(m)])
    o = np.argsort(a, kind="stable")
    indptr = np.zeros(n + 1, dtype=np.int64)
    np.add.at(indptr, a + 1, 1)
    indptr = np.cumsum(indptr)
    length = edges["length_m"].to_numpy(np.float64)

    prob = Problem(
        indptr=indptr, nbr=b[o].astype(np.int64), arc_edge=e[o].astype(np.int64), edge_id=edges["edge_id"].to_numpy(np.int64),
        edge_len=length, edge_miles=edges["corridor_miles"].to_numpy(float), edge_calm=calm, edge_pipeline=pipe,
        edge_plan=plan, edge_unit=edge_unit, units=units, trips={}, node_xy=bundle.node_xy, node_ids=bundle.idx_to_node_id,
    )

    # --- trips ---
    austin = load_austin_boundary(cfg, include_limited_purpose=False).geometry.iloc[0]
    shapely.prepare(austin)
    raw_sets = {}
    for y, nm in ((2024, "commute"), (2022, "commute_2022"), (2019, "commute_2019")):
        if (cfg.raw_dir / "census" / f"lodes_od_{y}_austin.parquet").exists():
            d = _lodes_pairs(cfg, bundle, austin, y)
            raw_sets[nm] = (d["a"].to_numpy(np.int64), d["b"].to_numpy(np.int64), d["w"].to_numpy(float))
    from atx_bike.analysis.latent_flow import build_everyday_gravity_pairs

    s, t, w = build_everyday_gravity_pairs(cfg, bundle, austin)
    d = pd.DataFrame({"a": s, "b": t, "w": w}).groupby(["a", "b"], as_index=False)["w"].sum()
    raw_sets["everyday"] = (d["a"].to_numpy(np.int64), d["b"].to_numpy(np.int64), d["w"].to_numpy(float))

    every = np.ones(m, dtype=bool)
    for nm, (s, t, w) in raw_sets.items():
        ts = _group(s, t, w, np.full(len(s), 12000.0 / DETOUR_MAX))
        prob.trips[nm] = ts
        direct = prob.distances(nm, every)
        good = np.isfinite(direct) & (direct > 0) & (direct <= 10000.0)
        prob.trips[nm] = _group(ts.src[good], ts.dst[good], ts.w[good], direct[good])
    return prob


def load_problem(cfg: StudyConfig | None = None, *, force: bool = False) -> Problem:
    """Build once, then reuse the pickled copy in ``data/outputs/packages/``."""
    import pickle

    cfg = cfg or load_config()
    path: Path = cfg.outputs_dir / "packages" / "problem.pkl"
    if path.exists() and not force:
        with path.open("rb") as fh:
            return pickle.load(fh)
    prob = build_problem(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as fh:
        pickle.dump(prob, fh, protocol=5)
    prob.units.to_parquet(path.with_name("units.parquet"))
    return prob
