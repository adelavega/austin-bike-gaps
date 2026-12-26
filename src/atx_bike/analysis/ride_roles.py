"""Ride roles: which streets matter for long rides, which for local connectivity, and which for both.

The main ranking mixes two different jobs a bikeway can do:

  * carry a **long ride** along a street (a 3 to 5 mile trip that stays on one corridor for a mile or more), and
  * make a **local connection** (a trip under about 1.5 miles to a school, shop, transit stop, or job, or a short
    link that joins two low-stress neighborhoods).

This module separates them. Trip demand is split by trip length and paired with the matching bypass test:

  long-ride score = sqrt(long-trip demand  x  no calm bypass for about a mile of the street)
  local score     = sqrt(local-trip demand x  mean(no calm bypass for these ~3 blocks, island connectivity))

Both parts have to be high for a score to be high: a street that long trips want but that has a calm
parallel route is not a long-ride gap, and neither is a street with no way around that no long trip uses.

Completed projects get the mirror-image questions, asked of today's low-stress network (including short
signalized crossings at traffic lights, matching the closure-detour router): how many long and local trips
have a calm route today that rides on the project, and how many residents and jobs would be cut off from
their low-stress network if the project were not there.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from atx_bike.analysis.latent_flow import _accumulate_shortest_path_flows, build_everyday_gravity_pairs
from atx_bike.analysis.segment_grid_scorer import SIGNAL_HOP_MAX_M, SIGNAL_HOP_PENALTY_M
from atx_bike.config import StudyConfig, is_current
from atx_bike.network.graphs import NetworkBundle, calm_edges, load_network_bundle
from atx_bike.spatial import load_austin_boundary
from atx_bike.viz.build_interactive_map import _geom_to_lines

MILE_M = 1609.344
LOCAL_MAX_M = 1.5 * MILE_M     # commutes up to 1.5 miles (straight line) count as local trips
LONG_MIN_M = 3.0 * MILE_M      # commutes of 3 to 5 miles (straight line) count as long rides
LONG_MAX_M = 5.0 * MILE_M
CALM_DETOUR_MAX = 1.30         # a calm route counts if it is at most 30% longer than the direct route
MIN_FRAGMENT_ACTIVITY = 100.0  # residents + jobs; smaller cut-off fragments are not counted (as for islands)
TOP_SHARE = 0.25               # a segment is "important" for a role when its score is in the top quarter
HIGH_DEMAND_AREA_SCORE = 50.0  # area demand score above this = high-demand area (the High and Very High tiers)
CORE_AREA_SCORE = 75.0         # area demand score above this = the core (the Very High tier)

FLOW_COLS = [
    "c_long_commute", "c_local_commute", "c_everyday",
    "ls_long_commute", "ls_local_commute", "ls_everyday",
]


def _pct_rank_pos(series: pd.Series) -> pd.Series:
    """Percentile rank (0-100) among positive values; zeros stay 0 (same convention as the segment scorer)."""
    s = series.fillna(0.0).astype(float)
    out = pd.Series(0.0, index=s.index)
    pos = s > 0
    if pos.any():
        out.loc[pos] = s.loc[pos].rank(pct=True) * 100.0
    return out


def _calm_edge_masks(bundle: NetworkBundle) -> tuple[pd.Series, pd.Series]:
    """Return ``(is_ls, is_sig_hop)`` over ``bundle.edges``, matching ``segment_grid_scorer``'s calm graph."""
    edges = bundle.edges
    is_ls = calm_edges(edges, "lts_built_today")
    sig_ids = set(bundle.nodes.loc[bundle.nodes["is_signalized"].fillna(False), "node_id"].astype(int).tolist())
    touches_sig = edges["u"].isin(sig_ids) | edges["v"].isin(sig_ids)
    not_fwy = ~edges["highway"].isin({"motorway", "motorway_link"})
    is_sig_hop = (~is_ls) & not_fwy & touches_sig & (edges["length_m"] <= SIGNAL_HOP_MAX_M)
    return is_ls, is_sig_hop


def _load_network(cfg: StudyConfig) -> NetworkBundle:
    """Network bundle whose edge table is the Built-Today master table (it carries ``lts_built_today``)."""
    bundle = load_network_bundle(cfg)
    edges = gpd.read_parquet(cfg.outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet")
    bundle.edges = edges.to_crs(cfg.metric_crs).reset_index(drop=True)
    return bundle


def compute_trip_flows(cfg: StudyConfig, bundle: NetworkBundle, *, force: bool = False) -> pd.DataFrame:
    """Route long and local trips, on every street (where trips want to go) and on calm streets only.

    Returns one row per network edge with the trips routed over it:
      ``c_*``  shortest path on every traversable street (the same desire-line model as the demand pillar)
      ``ls_*`` shortest path on today's low-stress network (plus short ``<= 65 m`` signalized crossings),
               counted only when that calm route is at most ``CALM_DETOUR_MAX`` times the direct one
    """
    out_dir = cfg.outputs_dir / "ride_roles"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "edge_trip_flows.parquet"
    master = cfg.outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet"
    if not force and is_current(out_path, master, cfg.processed_dir / "austin_destinations.parquet"):
        print(f"  [skip] {out_path.name} already exists (pass force=True to re-route)")
        return pd.read_parquet(out_path)

    edges = bundle.edges
    n_edges = int(edges["edge_id"].max()) + 1
    is_ls, is_sig_hop = _calm_edge_masks(bundle)
    edges["calm_route_weight_m"] = np.where(
        is_sig_hop.to_numpy(),
        edges["length_m"].to_numpy(dtype=np.float64) + SIGNAL_HOP_PENALTY_M,
        edges["length_m"].to_numpy(dtype=np.float64),
    )
    mat_c, pair_c = bundle.build_csr_matrix(edges["is_traversable_ideal"])
    mat_ls, pair_ls = bundle.build_csr_matrix(is_ls | is_sig_hop, weight_col="calm_route_weight_m")

    austin_geom = load_austin_boundary(cfg, include_limited_purpose=False).geometry.iloc[0]
    shapely.prepare(austin_geom)

    lodes = pd.read_parquet(cfg.processed_dir / "lodes_short_od_austin.parquet")
    h_in = shapely.within(shapely.points(lodes["h_x"].to_numpy(), lodes["h_y"].to_numpy()), austin_geom)
    w_in = shapely.within(shapely.points(lodes["w_x"].to_numpy(), lodes["w_y"].to_numpy()), austin_geom)
    lodes = lodes[h_in | w_in].copy()
    _, lodes["h_node"] = bundle.kdtree.query(lodes[["h_x", "h_y"]].to_numpy(), workers=-1)
    _, lodes["w_node"] = bundle.kdtree.query(lodes[["w_x", "w_y"]].to_numpy(), workers=-1)
    lodes = lodes[lodes["h_node"] != lodes["w_node"]]

    ev_src, ev_tgt, ev_w = build_everyday_gravity_pairs(cfg, bundle, austin_geom)
    trip_sets = {
        "long_commute": (lodes[(lodes["euclid_m"] > LONG_MIN_M) & (lodes["euclid_m"] <= LONG_MAX_M)], 15000.0),
        "local_commute": (lodes[lodes["euclid_m"] <= LOCAL_MAX_M], 8000.0),
    }
    flows: dict[str, np.ndarray] = {}
    stats = []
    for name, (sub, limit_c) in trip_sets.items():
        od = sub.groupby(["h_node", "w_node"], as_index=False)["total_jobs"].sum()
        src, tgt = od["h_node"].to_numpy(), od["w_node"].to_numpy()
        wts = od["total_jobs"].to_numpy(dtype=np.float64)
        stats.append(_route_both(name, mat_c, pair_c, mat_ls, pair_ls, src, tgt, wts, n_edges, limit_c, flows))
    stats.append(_route_both(
        "everyday", mat_c, pair_c, mat_ls, pair_ls,
        np.asarray(ev_src, dtype=np.int64), np.asarray(ev_tgt, dtype=np.int64), np.asarray(ev_w, dtype=np.float64),
        n_edges, 10000.0, flows,
    ))

    out = pd.DataFrame({"edge_id": np.arange(n_edges)})
    for col in FLOW_COLS:
        out[col] = flows[col]
    out.to_parquet(out_path, index=False)
    pd.DataFrame(stats).to_csv(out_dir / "trip_summary.csv", index=False)
    print(f"  [saved] {out_path}")
    return out


def _route_both(name, mat_c, pair_c, mat_ls, pair_ls, src, tgt, wts, n_edges, limit_c, flows) -> dict:
    """Route one trip set on every street, then on calm streets with the detour cap; record a summary row."""
    print(f"  Routing {len(src):,} {name.replace('_', ' ')} pairs ({wts.sum():,.0f} trips) on every street and on calm streets...")
    flow_c, dist_c = _accumulate_shortest_path_flows(mat_c, pair_c, src, tgt, wts, n_edges, limit_m=limit_c)
    ok = np.isfinite(dist_c) & (dist_c > 0)
    flow_ls, dist_ls = _accumulate_shortest_path_flows(
        mat_ls, pair_ls, src[ok], tgt[ok], wts[ok], n_edges,
        limit_m=CALM_DETOUR_MAX * limit_c, max_dist_m=CALM_DETOUR_MAX * dist_c[ok],
    )
    flows[f"c_{name}"] = flow_c
    flows[f"ls_{name}"] = flow_ls
    calm = np.isfinite(dist_ls) & (dist_ls <= CALM_DETOUR_MAX * dist_c[ok])
    total = float(wts[ok].sum())
    row = {
        "trip_set": name,
        "trips": round(total),
        "trips_with_calm_route": round(float(wts[ok][calm].sum())),
        "share_with_calm_route": round(float(wts[ok][calm].sum()) / max(total, 1.0), 4),
        "median_direct_miles": round(float(np.median(dist_c[ok])) / MILE_M, 2),
    }
    print(f"    {row['share_with_calm_route']:.1%} have a calm route today within {CALM_DETOUR_MAX - 1:.0%} of the direct one")
    return row


def _role(long_top: pd.Series, local_top: pd.Series) -> pd.Series:
    return pd.Series(
        np.select(
            [long_top & local_top, long_top, local_top],
            ["Both", "Long rides", "Local connectivity"],
            default="Neither",
        ),
        index=long_top.index,
    )


def score_segments(cfg: StudyConfig, flows: pd.DataFrame) -> gpd.GeoDataFrame:
    """Give every scored street segment a long-ride score, a local-connectivity score and a role."""
    seg_dir = cfg.outputs_dir / "segment_grid"
    seg = gpd.read_parquet(seg_dir / "austin_street_segments_scored.parquet")
    edge_map = pd.read_parquet(seg_dir / "segment_edge_map.parquet")

    # Trips on a segment = 85th percentile over its edges, the same summary the main scorer uses for demand.
    per_seg = (
        edge_map.merge(flows[["edge_id", "c_long_commute", "c_local_commute", "c_everyday"]], on="edge_id", how="left")
        .groupby("segment_id")[["c_long_commute", "c_local_commute", "c_everyday"]]
        .quantile(0.85)
    )
    seg = seg.merge(per_seg, left_on="segment_id", right_index=True, how="left")
    seg = seg.rename(columns={
        "c_long_commute": "long_trips", "c_local_commute": "local_commute_trips", "c_everyday": "local_everyday_trips",
    })
    for col in ["long_trips", "local_commute_trips", "local_everyday_trips"]:
        seg[col] = seg[col].fillna(0.0).round(1)

    seg["long_demand_pct"] = _pct_rank_pos(seg["long_trips"]).round(1)
    seg["local_demand_pct"] = (
        0.5 * _pct_rank_pos(seg["local_commute_trips"]) + 0.5 * _pct_rank_pos(seg["local_everyday_trips"])
    ).round(1)
    seg["local_gap_pct"] = (0.5 * seg["score_no_alternative"] + 0.5 * seg["score_connectivity"]).round(1)
    seg["long_ride_score"] = np.sqrt(seg["long_demand_pct"] * seg["score_no_alternative_ride"]).round(1)
    seg["local_score"] = np.sqrt(seg["local_demand_pct"] * seg["local_gap_pct"]).round(1)
    seg["both_score"] = seg[["long_ride_score", "local_score"]].min(axis=1)

    long_cut = float(seg["long_ride_score"].quantile(1.0 - TOP_SHARE))
    local_cut = float(seg["local_score"].quantile(1.0 - TOP_SHARE))
    seg["ride_role"] = _role(seg["long_ride_score"] >= long_cut, seg["local_score"] >= local_cut)
    seg["high_demand_area"] = seg["area_cycling_propensity"] > HIGH_DEMAND_AREA_SCORE
    for col in ["long_ride_score", "local_score", "both_score"]:
        seg[col.replace("_score", "_rank")] = seg[col].rank(ascending=False, method="min").astype(int)
    seg.attrs["long_cut"], seg.attrs["local_cut"] = long_cut, local_cut

    keep = [
        "segment_id", "segment_label", "street_name", "council_district", "corridor_miles", "plan_status", "project_name",
        "ride_role", "high_demand_area", "long_ride_score", "long_ride_rank", "local_score", "local_rank",
        "both_score", "both_rank", "long_trips", "long_demand_pct", "score_no_alternative_ride", "ride_extra_m",
        "ride_cutoff", "local_commute_trips", "local_everyday_trips", "local_demand_pct", "score_no_alternative",
        "alt_extra_m", "alt_cutoff", "score_connectivity", "islands_bridged_today", "unlocked_pop_jobs_today",
        "local_gap_pct", "area_cycling_propensity", "propensity_multiplier", "propensity_tier",
        "bike_first_prop_score", "bike_first_prop_rank", "geometry",
    ]
    out = seg[keep].sort_values(["both_score", "long_ride_score", "segment_id"], ascending=[False, False, True])
    out.attrs.update(seg.attrs)
    return out


def _activity_points(cfg: StudyConfig) -> tuple[np.ndarray, np.ndarray]:
    """Census-block residents and LODES jobs as weighted points (same sources as the island builder)."""
    blocks = gpd.read_parquet(cfg.raw_dir / "census" / "census_blocks_2020_austin.parquet").to_crs(cfg.metric_crs)
    b_pos = blocks[blocks["POP20"] > 0]
    bc = b_pos.geometry.centroid
    xy = [np.column_stack([bc.x.to_numpy(), bc.y.to_numpy()])]
    wt = [b_pos["POP20"].to_numpy(dtype=np.float64)]
    lodes_year = int(cfg.datasets["census"]["lodes_year"])
    wac = pd.read_parquet(cfg.raw_dir / "census" / f"lodes_wac_{lodes_year}_austin.parquet")
    jobs = blocks[["GEOID20", "geometry"]].merge(
        wac[["geoid20", "workplace_jobs"]], left_on="GEOID20", right_on="geoid20", how="inner"
    )
    if len(jobs) > 0:
        jc = jobs.geometry.centroid
        xy.append(np.column_stack([jc.x.to_numpy(), jc.y.to_numpy()]))
        wt.append(jobs["workplace_jobs"].to_numpy(dtype=np.float64))
    return np.vstack(xy), np.concatenate(wt)


def _removal_cutoffs(cfg: StudyConfig, bundle: NetworkBundle, groups: dict[str, np.ndarray]) -> pd.DataFrame:
    """Residents + jobs that lose their low-stress connection if a completed project's edges are taken away.

    Today's low-stress network (``LTS <= 2`` plus short ``<= 65 m`` signalized crossings at traffic lights,
    matching the closure-detour router) is rebuilt without the project. People and jobs are attached to the
    nearest genuine low-stress street (``LTS <= 2``) still standing within 250 m (the island builder's rule).
    For every island the project touches, the largest remaining piece is the island that survives; everyone
    who was on that island and is now on another piece, or has no low-stress street within reach, counts as
    cut off.
    """
    edges = bundle.edges
    is_ls, is_sig_hop = _calm_edge_masks(bundle)
    calm_mask = is_ls | is_sig_hop
    calm = edges[calm_mask]
    calm_is_ls = is_ls[calm_mask].to_numpy(dtype=bool)

    u_raw, v_raw = calm["u"].to_numpy(dtype=np.int64), calm["v"].to_numpy(dtype=np.int64)
    calm_edge_ids = calm["edge_id"].to_numpy(dtype=np.int64)
    calm_nodes = np.unique(np.concatenate([u_raw, v_raw]))
    u_idx, v_idx = np.searchsorted(calm_nodes, u_raw), np.searchsorted(calm_nodes, v_raw)
    n = len(calm_nodes)

    # Residents and jobs attach only to nodes that sit on a genuine LTS <= 2 street (never a high-stress signal hop)
    ls_node_mask = np.zeros(n, dtype=bool)
    ls_node_mask[u_idx[calm_is_ls]] = True
    ls_node_mask[v_idx[calm_is_ls]] = True
    ls_pos = np.flatnonzero(ls_node_mask)
    ls_xy = bundle.node_xy[[bundle.node_id_to_idx[int(calm_nodes[i])] for i in ls_pos]]
    tree = cKDTree(ls_xy)

    act_xy, act_w = _activity_points(cfg)
    k = 12
    dist, raw_cand = tree.query(act_xy, k=k, distance_upper_bound=250.0, workers=-1)
    reach = np.isfinite(dist[:, 0])
    act_w, raw_cand, dist = act_w[reach], raw_cand[reach], dist[reach]
    cand_ok = np.isfinite(dist)
    cand = np.where(cand_ok, ls_pos[np.clip(raw_cand, 0, len(ls_pos) - 1)], 0)

    def components(keep: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        adj = csr_matrix((np.ones(int(keep.sum()), dtype=np.int8), (u_idx[keep], v_idx[keep])), shape=(n, n))
        _, labels = connected_components(adj + adj.T, directed=False)
        keep_ls = keep & calm_is_ls
        ls_degree = np.bincount(np.concatenate([u_idx[keep_ls], v_idx[keep_ls]]), minlength=n)
        return labels, ls_degree

    base_labels, _ = components(np.ones(len(calm), dtype=bool))
    base_island = base_labels[cand[:, 0]]
    order = np.argsort(base_island, kind="stable")
    starts = np.searchsorted(base_island[order], np.arange(base_labels.max() + 2))

    rows = []
    for name, edge_ids in groups.items():
        gone = np.isin(calm_edge_ids, edge_ids)
        if not gone.any():
            rows.append({
                "project_name": name,
                "cut_off_pop_jobs": 0,
                "pieces_split_off": 0,
                "largest_piece_split_off": 0,
            })
            continue
        touched = np.unique(base_labels[np.concatenate([u_idx[gone], v_idx[gone]])])
        labels, ls_degree = components(~gone)
        cut_off, fragments, biggest = 0.0, 0, 0.0
        for isl in touched:
            pts = order[starts[isl]:starts[isl + 1]]
            if len(pts) == 0:
                continue
            ok = cand_ok[pts] & (ls_degree[cand[pts]] > 0)
            first = ok.argmax(axis=1)
            has = ok.any(axis=1)
            piece = np.where(has, labels[cand[pts, first]], -1)
            w = act_w[pts]
            stranded = float(w[~has].sum())
            sizes = pd.Series(w[has]).groupby(piece[has]).sum().sort_values(ascending=False)
            others = sizes.iloc[1:]
            cut_off += stranded + float(others.sum())
            big = others[others >= MIN_FRAGMENT_ACTIVITY]
            fragments += len(big)
            biggest = max(biggest, float(others.iloc[0]) if len(others) else 0.0)
        rows.append({
            "project_name": name,
            "cut_off_pop_jobs": round(cut_off),
            "pieces_split_off": fragments,
            "largest_piece_split_off": round(biggest),
        })
    return pd.DataFrame(rows)


def score_completed_projects(
    cfg: StudyConfig, bundle: NetworkBundle, flows: pd.DataFrame, *, min_miles: float = 0.25
) -> gpd.GeoDataFrame:
    """What completed city projects do today: calm long and local trips they carry, and what they hold together."""
    edges = bundle.edges.merge(flows, on="edge_id", how="left")
    done = edges[
        (edges["moped_phase"] == "Complete") & edges["in_austin_fp"] & (edges["lts_built_today"] <= 2)
        & edges["moped_project_name"].notna()
    ].copy()

    bg_prop = gpd.read_parquet(
        cfg.outputs_dir / "propensity_variant" / "neighborhood_cycling_propensity.parquet"
    ).to_crs(cfg.metric_crs)
    pts = gpd.GeoDataFrame(geometry=done.geometry.centroid, crs=cfg.metric_crs, index=done.index)
    j = gpd.sjoin_nearest(
        pts, bg_prop[["area_cycling_propensity", "propensity_multiplier", "geometry"]], how="left", max_distance=1500.0
    )
    j = j[~j.index.duplicated(keep="first")]
    done["area_cycling_propensity"] = j["area_cycling_propensity"].reindex(done.index).fillna(50.0)
    done["propensity_multiplier"] = j["propensity_multiplier"].reindex(done.index).fillna(0.85)

    def wavg(g: pd.DataFrame, col: str) -> float:
        w = g["corridor_miles"].to_numpy()
        return float(np.average(g[col].to_numpy(), weights=w)) if w.sum() > 0 else float(g[col].mean())

    rows = []
    for name, g in done.groupby("moped_project_name"):
        districts = g.groupby("council_district")["corridor_miles"].sum().sort_values(ascending=False)
        facility = g.groupby("facility_built_today")["corridor_miles"].sum().idxmax()
        rows.append({
            "project_name": str(name),
            "miles": round(float(g["corridor_miles"].sum()), 2),
            "council_district": int(districts.index[0]) if len(districts) and pd.notna(districts.index[0]) else 0,
            "facility": str(facility),
            "long_trips": round(float(g["ls_long_commute"].quantile(0.85)), 1),
            "local_commute_trips": round(float(g["ls_local_commute"].quantile(0.85)), 1),
            "local_everyday_trips": round(float(g["ls_everyday"].quantile(0.85)), 1),
            "area_cycling_propensity": round(wavg(g, "area_cycling_propensity"), 1),
            "propensity_multiplier": round(wavg(g, "propensity_multiplier"), 3),
        })
    proj = pd.DataFrame(rows)
    proj = proj[proj["miles"] >= min_miles].reset_index(drop=True)
    geoms = done.dissolve(by="moped_project_name").geometry
    proj = gpd.GeoDataFrame(proj, geometry=proj["project_name"].map(geoms).to_numpy(), crs=cfg.metric_crs)

    groups = {
        str(name): g["edge_id"].to_numpy(dtype=np.int64)
        for name, g in done.groupby("moped_project_name") if str(name) in set(proj["project_name"])
    }
    proj = proj.merge(_removal_cutoffs(cfg, bundle, groups), on="project_name", how="left")

    proj["long_pct"] = _pct_rank_pos(proj["long_trips"]).round(1)
    proj["local_pct"] = (
        0.5 * _pct_rank_pos(proj["local_commute_trips"]) + 0.5 * _pct_rank_pos(proj["local_everyday_trips"])
    ).round(1)
    proj["holds_together_pct"] = _pct_rank_pos(proj["cut_off_pop_jobs"]).round(1)
    proj["ride_role"] = _role(
        proj["long_pct"] >= float(proj["long_pct"].quantile(1.0 - TOP_SHARE)),
        proj["local_pct"] >= float(proj["local_pct"].quantile(1.0 - TOP_SHARE)),
    )
    proj["high_demand_area"] = proj["area_cycling_propensity"] > HIGH_DEMAND_AREA_SCORE
    return proj.sort_values(["long_pct", "local_pct"], ascending=False).reset_index(drop=True)


def run_ride_roles(cfg: StudyConfig, *, force_routing: bool = False) -> None:
    """Route the trips (cached), score segments and completed projects, and write the outputs."""
    out_dir = cfg.outputs_dir / "ride_roles"
    out_dir.mkdir(parents=True, exist_ok=True)
    print("[ride roles] Loading the network...")
    bundle = _load_network(cfg)
    print("[ride roles] 1/3 Long and local trips")
    flows = compute_trip_flows(cfg, bundle, force=force_routing)
    print("[ride roles] 2/3 Street segments")
    seg = score_segments(cfg, flows)
    seg.to_parquet(out_dir / "segment_ride_roles.parquet", index=False)
    pd.DataFrame(seg.drop(columns=["geometry"])).to_csv(out_dir / "segment_ride_roles.csv", index=False)
    print(f"  top quarter starts at {seg.attrs['long_cut']:.1f} (long rides) and {seg.attrs['local_cut']:.1f} (local)")
    print(seg["ride_role"].value_counts().to_string())
    print("[ride roles] 3/3 Completed projects")
    done = score_completed_projects(cfg, bundle, flows)
    pd.DataFrame(done.drop(columns=["geometry"])).to_csv(out_dir / "completed_project_ride_roles.csv", index=False)
    print(done["ride_role"].value_counts().to_string())
    write_site_payload(cfg, seg, done)
    print(f"[ride roles] Saved to {out_dir}")


def _area_code(score: pd.Series) -> pd.Series:
    """0 = elsewhere, 1 = high-demand area, 2 = the core (very high demand)."""
    return (score > HIGH_DEMAND_AREA_SCORE).astype(int) + (score > CORE_AREA_SCORE).astype(int)


def write_site_payload(cfg: StudyConfig, seg: gpd.GeoDataFrame, done: gpd.GeoDataFrame) -> Path:
    """Compact rows for docs/ride-roles.html (``scripts/14_refresh_site_data.py`` embeds them in the page)."""
    roles = ["Neither", "Long rides", "Local connectivity", "Both"]
    seg_rows = [
        [
            r.segment_id, roles.index(r.ride_role), int(_area_code(pd.Series([r.area_cycling_propensity])).iloc[0]),
            float(r.long_ride_score), float(r.local_score),
            int(round(r.long_trips)), float(r.long_demand_pct), float(r.score_no_alternative_ride), int(r.ride_extra_m),
            int(bool(r.ride_cutoff)),
            int(round(r.local_commute_trips)), int(round(r.local_everyday_trips)), float(r.local_demand_pct),
            float(r.score_no_alternative), int(r.alt_extra_m), int(bool(r.alt_cutoff)), float(r.score_connectivity),
            int(r.islands_bridged_today), int(round(r.unlocked_pop_jobs_today)), int(r.bike_first_prop_rank),
        ]
        for r in seg.itertuples()
    ]

    # Completed projects are drawn on the street map's grid (same origin and 20 m unit as the map page).
    minx, miny, _, _ = load_austin_boundary(cfg, include_limited_purpose=False).geometry.iloc[0].bounds
    x0, y0, unit_m = math.floor((minx - 1200.0) / 100.0) * 100.0, math.floor((miny - 1200.0) / 100.0) * 100.0, 20.0
    area = _area_code(done["area_cycling_propensity"])
    done_rows = []
    for r, a in zip(done.itertuples(), area):
        c = r.geometry.centroid
        done_rows.append([
            r.project_name, float(r.miles), int(r.council_district), r.facility, roles.index(r.ride_role), int(a),
            int(round(r.long_trips)), int(round(r.local_commute_trips)), int(round(r.local_everyday_trips)),
            float(r.long_pct), float(r.local_pct), int(r.cut_off_pop_jobs), int(r.pieces_split_off),
            int(round((c.x - x0) / unit_m)), int(round((c.y - y0) / unit_m)),
            _geom_to_lines(r.geometry, x0, y0, unit_m, tol_m=20.0, min_len_m=20.0),
        ])

    trips = pd.read_csv(cfg.outputs_dir / "ride_roles" / "trip_summary.csv")
    payload = {
        "cuts": {"long": round(seg.attrs["long_cut"], 1), "local": round(seg.attrs["local_cut"], 1)},
        "trips": {
            r.trip_set: [int(r.trips), int(r.trips_with_calm_route), float(r.share_with_calm_route), float(r.median_direct_miles)]
            for r in trips.itertuples()
        },
        "segs": seg_rows,
        "done": done_rows,
    }
    path = cfg.outputs_dir / "ride_roles" / "site_payload.json"
    path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print(f"  [saved] {path}")
    return path
