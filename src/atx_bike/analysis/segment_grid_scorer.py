"""Plan-Blind Uniform Street-Segment (~3-4 Block / ~0.3 mi) Prioritization Engine.

Solves three core limitations of project-level & car-crash-heavy prioritization:
  1. Arbitrary city project lengths (e.g., 11-mile trail packages vs. 0.2-mile gaps).
  2. Plan-centric blind spots — high-stress streets omitted from the Bike Plan OR recommended
     in the 2023 Bike Plan yet missing from Austin's AAA Priority Network delivery tracker.
  3. Parallel-alternative & car-crash bias — computes each ~3-block segment's Built-Today
     closure detour (how much farther a trip along the street has to go on calm streets if this
     segment is closed, routed on the real network) to distinguish true irreplaceable
     chokepoints from big arterials that already have a connected calm way around,
     AND separates Bike/Ped-only crashes from all motor-vehicle crashes.
     The same test is run a second time with about a mile of the street closed around the
     segment (the longer-ride test): a segment that is easy to get around on its own can still
     sit on a street where a rider would have to zigzag block after block to avoid it.

Preserves ALL 6 normalized 0-100 pillar sub-scores so users can switch cleanly between:
  - Original Balanced (preserved exact formula)
  - No-Alternative Gaps (Bike-First)
  - Safety & Stroad Urgency
  - Live Custom Weights + Area Cycling Propensity weighting
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree
from shapely.ops import linemerge

from atx_bike.analysis.segment_project_rollup import is_umbrella_project
from atx_bike.config import StudyConfig
from atx_bike.network.graphs import calm_edges


_ABBREV_RULES = [
    (r"\bBoulevard\b", "Blvd"),
    (r"\bStreet\b", "St"),
    (r"\bAvenue\b", "Ave"),
    (r"\bDrive\b", "Dr"),
    (r"\bRoad\b", "Rd"),
    (r"\bLane\b", "Ln"),
    (r"\bParkway\b", "Pkwy"),
    (r"\bExpressway\b", "Expy"),
    (r"\bHighway\b", "Hwy"),
    (r"\bFrontage\b", "Frntg"),
    (r"\bCircle\b", "Cir"),
    (r"\bCourt\b", "Ct"),
    (r"\bTrail\b", "Trl"),
    (r"\bPlace\b", "Pl"),
    (r"\bTerrace\b", "Ter"),
    (r"\bNorth\b", "N"),
    (r"\bSouth\b", "S"),
    (r"\bEast\b", "E"),
    (r"\bWest\b", "W"),
    (r"\bMartin Luther King Junior\b", "MLK Jr"),
    (r"\bMartin Luther King Jr\.?\b", "MLK Jr"),
]

# TxDOT freeway frontage / service road name patterns to exclude
_FRONTAGE_RE = re.compile(
    r"(\bInterstate\s*35\b|\bIH\s*35\b|\bI-35\b"
    r"|\bMopac\b|\bLoop\s*1\b"
    r"|\bBen\s*White\b"
    r"|\bResearch\s*Blvd\b"
    r"|\bUS\s*(Hwy\s*)?(183|290)\b"
    r"|\bState\s*Hwy\s*(71|45|130)\b|\bHwy\s*71\b|\bBastrop\s*Hwy\b"
    r"|\bService\s*Rd\b|\bSvrd\b|\bFrntg\b|\bFrontage\b|\bRamp\b|\bTurnaround\b)",
    flags=re.IGNORECASE,
)


def _short_street(name: str) -> str:
    s = str(name).strip()
    if not s:
        return ""
    if s.isupper() and len(s) > 3:
        s = s.title()
        for a, b in [
            ("Mlk", "MLK"), ("Fm ", "FM "), ("Rm ", "RM "), ("Us ", "US "),
            ("Sh ", "SH "), ("Ih ", "I-"), ("1St", "1st"), ("2Nd", "2nd"),
            ("3Rd", "3rd"), ("4Th", "4th"), ("5Th", "5th"), ("6Th", "6th"),
            ("7Th", "7th"), ("8Th", "8th"), ("9Th", "9th"), ("0Th", "0th"),
        ]:
            s = s.replace(a, b)
    for pat, rep in _ABBREV_RULES:
        s = re.sub(pat, rep, s, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", s).strip()


def _canonical_corridor_key(name: str) -> str:
    """Normalize street name so 'North Lamar Boulevard' & 'N LAMAR BLVD' group together."""
    s = _short_street(name).lower()
    s = re.sub(r"\b(northbound|southbound|eastbound|westbound|nb|sb|eb|wb|svrd|frntg)\b", "", s)
    s = re.sub(r"[^a-z0-9 ]+", "", s)
    return re.sub(r"\s+", " ", s).strip()


def _pct_rank_pos(series: pd.Series) -> pd.Series:
    s = pd.to_numeric(series, errors="coerce").fillna(0.0)
    pos = s > 0
    out = pd.Series(0.0, index=s.index)
    if pos.any():
        out.loc[pos] = s.loc[pos].rank(pct=True) * 100.0
    return out


def _build_node_cross_streets(all_edges: gpd.GeoDataFrame) -> dict[int, list[tuple[int, str]]]:
    """Map every graph node_id -> sorted list of (road_class_rank, short_street_name)."""
    cls_rank = {
        "primary": 1, "trunk": 1, "secondary": 2, "tertiary": 3,
        "unclassified": 4, "residential": 5, "living_street": 6,
    }
    node_streets: dict[int, dict[str, int]] = defaultdict(dict)
    names = (
        all_edges["name"]
        .fillna(all_edges["ctn_full_street_name"])
        .fillna(all_edges["coa_full_street_name"])
        .fillna("")
        .astype(str)
    )
    hwys = all_edges["highway"].fillna("").astype(str)
    us = all_edges["u"].to_numpy()
    vs = all_edges["v"].to_numpy()

    for u, v, nm, hw in zip(us, vs, names, hwys):
        if not nm or nm == "nan" or hw in {"service", "footway", "path", "cycleway", "track", "motorway", "motorway_link"}:
            continue
        sn = _short_street(nm)
        if not sn:
            continue
        rk = cls_rank.get(hw, 7)
        if rk < node_streets[int(u)].get(sn, 99):
            node_streets[int(u)][sn] = rk
        if rk < node_streets[int(v)].get(sn, 99):
            node_streets[int(v)][sn] = rk

    return {
        nid: sorted([(rk, nm) for nm, rk in d.items()], key=lambda x: (x[0], x[1]))
        for nid, d in node_streets.items()
    }


# --- Tunable scoring constants (kept in one place so they are easy to audit and change) ---
MIN_ISLAND_ACTIVITY = 100.0     # residents + jobs; smaller low-stress fragments are not counted as islands
SIGNAL_HOP_MAX_M = 65.0         # short high-stress hop allowed at a signalized node
SIGNAL_HOP_PENALTY_M = 55.0
DETOUR_GRACE_M = 0.25 * 1609.344   # 402 m: detours up to here score 0
DETOUR_SPAN_M = 1650.0             # score reaches 100 at grace + span (~2,052 m of extra distance)
DETOUR_CAP_M = DETOUR_GRACE_M + DETOUR_SPAN_M
DETOUR_RUNUP_M = 400.0             # the trip starts and ends this far along the street beyond the segment
RIDE_EXTEND_M = 500.0               # longer-ride test: close about this much more of the street on each side
STRAIGHT_ON_MAX_TURN_DEG = 40.0    # a bigger turn than this is a different street, not the same one carrying on
DETOUR_ACCESS_M = 150.0            # how far a rider may go on any street to get between this street and calm streets
_NOT_A_STREET = {"service", "footway", "path", "cycleway", "track", "steps", "pedestrian", "bridleway", "corridor"}
# True cuts each street into equal pieces instead of 500 m pieces plus a short leftover. It trims the
# small remaining tendency of longer segments to score higher, but renumbers every segment.
EQUAL_LENGTH_BINS = False
_BIG = 1.0e12

# Default "No-alt gaps (bike-first)" lens. Bike/ped crash counts on ~0.3 mi segments are too sparse to
# rank on (most segments have zero, and one crash moves a segment from the bottom to the upper half),
# so safety carries a small weight and demand carries the difference. The bypass weight is split between
# the segment on its own (a single missing link) and the longer ride along the street through it.
BIKE_FIRST_WEIGHTS = {
    "no_alternative": 0.20,
    "no_alternative_ride": 0.15,
    "connectivity": 0.20,
    "demand": 0.35,
    "safety_bikeped": 0.05,
    "equity": 0.05,
}


def _build_low_stress_islands(
    all_edges: gpd.GeoDataFrame,
    nodes_gdf: gpd.GeoDataFrame,
    cfg: StudyConfig,
):
    """Label Built-Today low-stress islands (connected LTS <= 2 components) and their residents + jobs.

    Uses the whole study-area network rather than only Austin Full Purpose edges, so that a calm street
    passing through an enclave (Sunset Valley, Rollingwood, West Lake Hills) is not cut into separate islands.
    """
    ls = all_edges[calm_edges(all_edges, "lts_built_today")]
    u_raw = ls["u"].to_numpy(dtype=np.int64)
    v_raw = ls["v"].to_numpy(dtype=np.int64)
    ls_nodes = np.unique(np.concatenate([u_raw, v_raw]))
    u_idx = np.searchsorted(ls_nodes, u_raw)
    v_idx = np.searchsorted(ls_nodes, v_raw)
    n_ls = len(ls_nodes)
    adj_isl = csr_matrix((np.ones(len(u_idx), dtype=np.int8), (u_idx, v_idx)), shape=(n_ls, n_ls))
    adj_isl = adj_isl + adj_isl.T
    _, labels = connected_components(adj_isl, directed=False)
    node_to_island = {int(nid): int(lbl) for nid, lbl in zip(ls_nodes, labels)}

    # KDTree for island activity & segment-to-island proximity
    nd = nodes_gdf.set_index("node_id")
    valid_mask = np.isin(ls_nodes, nd.index.to_numpy())
    ls_valid_ids = ls_nodes[valid_mask]
    ls_valid_dense = np.where(valid_mask)[0].astype(np.int32)
    ls_nd = nd.loc[ls_valid_ids]
    ls_xy = np.column_stack([ls_nd.geometry.x.to_numpy(), ls_nd.geometry.y.to_numpy()])
    ls_isl = labels[ls_valid_dense].astype(np.int64)
    ls_tree = cKDTree(ls_xy)

    # Attribute Census block pop + LODES jobs to nearest low-stress node (within 250 m)
    island_activity: dict[int, float] = defaultdict(float)
    blocks = gpd.read_parquet(cfg.raw_dir / "census" / "census_blocks_2020_austin.parquet").to_crs(cfg.metric_crs)
    b_pos = blocks[blocks["POP20"] > 0]
    bc = b_pos.geometry.centroid
    b_xy = np.column_stack([bc.x.to_numpy(), bc.y.to_numpy()])
    dist_b, idx_b = ls_tree.query(b_xy, distance_upper_bound=250.0)
    ok_b = np.isfinite(dist_b)
    for isl, pop in zip(ls_isl[idx_b[ok_b]], b_pos["POP20"].to_numpy()[ok_b]):
        island_activity[int(isl)] += float(pop)

    lodes_year = int(cfg.datasets["census"]["lodes_year"])
    wac = pd.read_parquet(cfg.raw_dir / "census" / f"lodes_wac_{lodes_year}_austin.parquet")
    blk_jobs = blocks[["GEOID20", "geometry"]].merge(
        wac[["geoid20", "workplace_jobs"]], left_on="GEOID20", right_on="geoid20", how="inner"
    )
    if len(blk_jobs) > 0:
        jc = blk_jobs.geometry.centroid
        j_xy = np.column_stack([jc.x.to_numpy(), jc.y.to_numpy()])
        dist_j, idx_j = ls_tree.query(j_xy, distance_upper_bound=250.0)
        ok_j = np.isfinite(dist_j)
        for isl, jobs in zip(ls_isl[idx_j[ok_j]], blk_jobs["workplace_jobs"].to_numpy()[ok_j]):
            island_activity[int(isl)] += float(jobs)

    return node_to_island, dict(island_activity), ls_tree, ls_isl


def _bridged_islands(touched: set[int], island_activity: dict[int, float]) -> tuple[int, float]:
    """Count the populated islands a segment joins and the residents + jobs it would newly connect.

    Only islands holding at least ``MIN_ISLAND_ACTIVITY`` residents + jobs count. A stub of calm street or a
    stretch of path with nobody living or working on it is not an island worth bridging, and counting those
    made the old tally grow with the number of driveways and side paths a segment happened to touch.
    """
    acts = sorted(
        (island_activity.get(i, 0.0) for i in touched if island_activity.get(i, 0.0) >= MIN_ISLAND_ACTIVITY),
        reverse=True,
    )
    if len(acts) < 2:
        return 0, 0.0
    return len(acts) - 1, float(sum(acts[1:]))


def _segment_end_nodes(seg_edges: pd.DataFrame, rest_of_street: pd.DataFrame, node_t: list[tuple]) -> tuple[tuple, tuple]:
    """The two ends of a segment: where the street carries on into a neighbouring segment, or where it stops.

    ``node_t`` holds the segment's nodes sorted along the street's main axis. On a straight street its first
    and last entries are the ends. On a street that curves back on itself (a circle, a crescent) the nodes
    furthest along the axis can sit in the middle of the segment, which would start the detour trip inside
    the closed stretch. So the ends are picked among the nodes that touch the rest of the street or that have
    only one of the segment's edges, taking the pair furthest apart.
    """
    first, last = node_t[0], node_t[-1]
    seg_u = seg_edges["u"].to_numpy(dtype=np.int64)
    seg_v = seg_edges["v"].to_numpy(dtype=np.int64)
    nodes, counts = np.unique(np.concatenate([seg_u, seg_v]), return_counts=True)
    single = set(nodes[counts == 1].tolist())
    joins = set(rest_of_street["u"].astype(np.int64).tolist()) | set(rest_of_street["v"].astype(np.int64).tolist())
    cand = [x for x in node_t if x[1] in single or x[1] in joins]
    if len(cand) < 2:
        # One end closes on itself (a small loop): fall back on the junctions with cross streets
        cand = [x for x in node_t if x[1] in single or x[1] in joins or x[2]]
    if len(cand) < 2:
        return first, last
    xy = np.array([[x[3], x[4]] for x in cand], dtype=np.float64)
    gap = np.hypot(xy[:, None, 0] - xy[None, :, 0], xy[:, None, 1] - xy[None, :, 1])
    i, j = np.unravel_index(int(np.argmax(gap)), gap.shape)
    # Keep the axis ends when the candidates are bunched at one end (two carriageways that merge where the street stops)
    if gap[i, j] < 0.5 * math.hypot(last[3] - first[3], last[4] - first[4]):
        return first, last
    return (cand[i], cand[j]) if cand[i][0] <= cand[j][0] else (cand[j], cand[i])


def _segment_end_clusters_and_span(
    seg_edges: pd.DataFrame,
    rest_of_street: pd.DataFrame,
    node_t: list[tuple],
    c_miles: float,
) -> tuple[list[int], list[int], float]:
    """Find carriageway end-node clusters (End A, End B) and true along-street span for a segment.

    On a divided dual-carriageway street, ``seg_edges`` has two separate one-way carriageway components
    (e.g. NB and SB, or EB and WB). Picking a single ``(end_a, end_b)`` pair by ``argmax(gap)`` lands on
    opposite carriageways across the diagonal, forcing a median crossover in the single-segment test and
    inflating ``direct_span`` when ``c_miles`` or diagonal width is used.

    Here each major carriageway component gets its own ``(ca, cb)`` aligned to the primary ``(end_a, end_b)``
    orientation, so both carriageways are represented in ``cluster_a`` and ``cluster_b`` and ``direct_span``
    reflects the actual shortest-path distance along the carriageway within the segment.
    """
    end_a, end_b = _segment_end_nodes(seg_edges, rest_of_street, node_t)
    euclid_ab = math.hypot(end_b[3] - end_a[3], end_b[4] - end_a[4])

    seg_u = seg_edges["u"].to_numpy(dtype=np.int64)
    seg_v = seg_edges["v"].to_numpy(dtype=np.int64)
    seg_len = seg_edges["length_m"].to_numpy(dtype=np.float64).clip(min=1.0)
    uniq_n = np.unique(np.concatenate([seg_u, seg_v]))
    n_loc = len(uniq_n)

    if n_loc < 2:
        return [int(end_a[1])], [int(end_b[1])], max(euclid_ab, c_miles * 1609.344)

    ui_l = np.searchsorted(uniq_n, seg_u)
    vi_l = np.searchsorted(uniq_n, seg_v)
    adj_l = csr_matrix(
        (np.concatenate([seg_len, seg_len]), (np.concatenate([ui_l, vi_l]), np.concatenate([vi_l, ui_l]))),
        shape=(n_loc, n_loc),
    )
    n_comp, comp_lbl = connected_components(adj_l, directed=False)
    edge_comp = comp_lbl[ui_l]
    comp_len = {int(c): float(seg_len[edge_comp == c].sum()) for c in range(n_comp)}
    max_comp_len = max(comp_len.values()) if comp_len else 0.0

    cluster_a: list[int] = [int(end_a[1])]
    cluster_b: list[int] = [int(end_b[1])]
    comp_spans: list[float] = []

    for cid in range(n_comp):
        c_nodes = set(uniq_n[comp_lbl == cid].tolist())
        is_major = (
            comp_len.get(cid, 0.0) >= max(45.0, 0.30 * max_comp_len)
            or int(end_a[1]) in c_nodes
            or int(end_b[1]) in c_nodes
        )
        if not is_major:
            continue
        sub_nt = [x for x in node_t if int(x[1]) in c_nodes]
        if len(sub_nt) < 2:
            continue
        sub_e = seg_edges.iloc[np.where(edge_comp == cid)[0]]
        ca, cb = _segment_end_nodes(sub_e, rest_of_street, sub_nt)
        d_same = math.hypot(ca[3] - end_a[3], ca[4] - end_a[4]) + math.hypot(cb[3] - end_b[3], cb[4] - end_b[4])
        d_swap = math.hypot(cb[3] - end_a[3], cb[4] - end_a[4]) + math.hypot(ca[3] - end_b[3], ca[4] - end_b[4])
        if d_swap < d_same:
            ca, cb = cb, ca
        ca_id, cb_id = int(ca[1]), int(cb[1])
        if ca_id != cb_id:
            ia_l = int(np.searchsorted(uniq_n, ca_id))
            ib_l = int(np.searchsorted(uniq_n, cb_id))
            sp_d = float(dijkstra(adj_l, directed=False, indices=ia_l)[ib_l])
            if np.isfinite(sp_d) and sp_d > 0.0:
                comp_spans.append(sp_d)
        if ca_id not in cluster_a and ca_id not in cluster_b:
            cluster_a.append(ca_id)
        if cb_id not in cluster_b and cb_id not in cluster_a:
            cluster_b.append(cb_id)

    # Also capture parallel carriageway ends when a median crossover inside the segment merges components
    _, counts = np.unique(np.concatenate([seg_u, seg_v]), return_counts=True)
    single = set(uniq_n[counts == 1].tolist())
    joins = set(rest_of_street["u"].astype(np.int64).tolist()) | set(rest_of_street["v"].astype(np.int64).tolist())
    r_end = min(38.0, 0.18 * euclid_ab)
    if r_end > 4.0:
        for x in node_t:
            nid = int(x[1])
            if nid not in single and nid not in joins:
                continue
            if len(cluster_a) < 3 and nid not in cluster_a and nid not in cluster_b:
                if math.hypot(x[3] - end_a[3], x[4] - end_a[4]) <= r_end:
                    cluster_a.append(nid)
                    continue
            if len(cluster_b) < 3 and nid not in cluster_b and nid not in cluster_a:
                if math.hypot(x[3] - end_b[3], x[4] - end_b[4]) <= r_end:
                    cluster_b.append(nid)

    if comp_spans:
        direct_span = max(euclid_ab, float(np.median(comp_spans)))
    else:
        direct_span = max(euclid_ab, min(c_miles * 1609.344, max(1.35 * euclid_ab, 80.0)))
    return cluster_a[:3], cluster_b[:3], direct_span


def _compute_paired_closure_detours(
    all_edges: gpd.GeoDataFrame,
    nodes_gdf: gpd.GeoDataFrame,
    seg_edge_ids: list[np.ndarray],
    seg_corridor: list[int],
    seg_corridor_key: list[str],
    corridor_edge_ids: dict[int, np.ndarray],
    seg_end_clusters: list[tuple[list[int], list[int]]],
    seg_direct_m: list[float],
    node_xy: dict[int, tuple[float, float]],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Paired Built-Today closure detours for each ~3-block segment and its ~1-mile corridor stretch.

    Evaluates both closures on the same outer trip along the street (from up to ``DETOUR_RUNUP_M`` before
    the ~1-mile stretch ``E_ride`` to up to ``DETOUR_RUNUP_M`` past it) so the single-segment graph ``w_seg``
    is a strict relaxation of the longer-ride graph ``w_ride`` (``w_seg <= w_ride`` on every edge):

      * In ``w_ride``, the entire ~1-mile stretch ``E_ride`` (``[lo..hi]``) is closed, with ``DETOUR_ACCESS_M``
        side-street access around the outer run-up and run-out approaches (non-touching: ``<= 0.45 * around``).
      * In ``w_seg``, only segment ``s`` (``E_seg ⊆ E_ride``) is closed: neighboring corridor segments
        ``E_ride \\ E_seg`` remain open, and local ``DETOUR_ACCESS_M`` side-street access is also granted around
        the segment's immediate approaches (capped so no Side-A access halo can touch any Side-B access halo
        across ``E_seg`` on high-stress streets).

    Because ``w_seg <= w_ride`` edge-by-edge and both tests share the exact same outer carriageway trip(s)
    and ``straight`` along-street baseline, ``0 <= alt_extra_m <= ride_extra_m`` holds on 100% of segments:
    closing a ~1-mile stretch around a segment can never make the calm detour shorter than closing the
    segment alone, while a local 3-block zigzag still scores low on ``alt_extra_m`` and high on ``ride_extra_m``.
    """
    n_seg = len(seg_edge_ids)
    direct = np.asarray(seg_direct_m, dtype=np.float64)
    alt_extra = np.full(n_seg, DETOUR_CAP_M, dtype=np.float64)
    alt_cutoff = np.ones(n_seg, dtype=bool)
    ride_extra = np.full(n_seg, DETOUR_CAP_M, dtype=np.float64)
    ride_cutoff = np.ones(n_seg, dtype=bool)
    ride_closed = direct.copy()

    e = all_edges[~all_edges["highway"].isin({"motorway", "motorway_link"})]
    eid = e["edge_id"].to_numpy(dtype=np.int64)
    u = e["u"].to_numpy(dtype=np.int64)
    v = e["v"].to_numpy(dtype=np.int64)
    length = e["length_m"].to_numpy(dtype=np.float64).clip(min=1.0)
    is_ls = calm_edges(e, "lts_built_today").to_numpy()
    is_street = (~e["highway"].isin(_NOT_A_STREET)).to_numpy()

    # Canonical street key for every street edge (including LTS <= 2 blocks of the same named street)
    raw_nm = (
        e["name"]
        .fillna(e["ctn_full_street_name"])
        .fillna(e["coa_full_street_name"])
        .fillna(e["ref"])
        .fillna("")
        .astype(str)
    )
    uniq_raw = raw_nm.unique()
    raw_to_ckey = {nm: _canonical_corridor_key(nm) for nm in uniq_raw}
    e_ckey = raw_nm.map(raw_to_ckey).to_numpy()

    sig_ids = nodes_gdf.loc[nodes_gdf["is_signalized"].fillna(False), "node_id"].to_numpy(dtype=np.int64)
    touches_sig = np.isin(u, sig_ids) | np.isin(v, sig_ids)
    is_hop = (~is_ls) & touches_sig & (length <= SIGNAL_HOP_MAX_M)

    n_eid = int(all_edges["edge_id"].max()) + 1
    corr_of_edge = np.full(n_eid, -1, dtype=np.int64)
    for c, ids in corridor_edge_ids.items():
        corr_of_edge[ids] = c
    e_corr = corr_of_edge[eid]
    is_corr = e_corr >= 0

    # Compass direction of each edge as it leaves its u end and as it leaves its v end
    geoms = e.geometry.to_numpy()
    n_pts = shapely.get_num_points(geoms)
    has_line = n_pts >= 2
    safe = np.where(has_line, geoms, shapely.LineString([(0.0, 0.0), (1.0, 0.0)]))
    last = np.maximum(shapely.get_num_points(safe) - 1, 1)
    p0 = shapely.get_coordinates(shapely.get_point(safe, 0))
    p1 = shapely.get_coordinates(shapely.get_point(safe, 1))
    q0 = shapely.get_coordinates(shapely.get_point(safe, last))
    q1 = shapely.get_coordinates(shapely.get_point(safe, last - 1))
    nd_xy = nodes_gdf.set_index("node_id").geometry
    ux = nd_xy.x.reindex(u).to_numpy()
    uy = nd_xy.y.reindex(u).to_numpy()
    starts_at_u = np.hypot(p0[:, 0] - ux, p0[:, 1] - uy) <= np.hypot(q0[:, 0] - ux, q0[:, 1] - uy)
    head_first = np.degrees(np.arctan2(p1[:, 1] - p0[:, 1], p1[:, 0] - p0[:, 0]))
    head_last = np.degrees(np.arctan2(q1[:, 1] - q0[:, 1], q1[:, 0] - q0[:, 0]))
    head_u = np.where(starts_at_u, head_first, head_last)
    head_v = np.where(starts_at_u, head_last, head_first)
    is_street = is_street & has_line & np.isfinite(ux)

    node_ids = np.unique(np.concatenate([u, v]))
    n = len(node_ids)
    ui = np.searchsorted(node_ids, u)
    vi = np.searchsorted(node_ids, v)
    not_loop = ui != vi
    ui, vi, length = ui[not_loop], vi[not_loop], length[not_loop]
    is_ls, is_hop, is_corr, is_street = is_ls[not_loop], is_hop[not_loop], is_corr[not_loop], is_street[not_loop]
    e_corr = e_corr[not_loop]
    e_ckey = e_ckey[not_loop]
    row_of_edge = np.full(n_eid, -1, dtype=np.int64)
    row_of_edge[eid[not_loop]] = np.arange(int(not_loop.sum()))
    in_s = np.zeros(int(not_loop.sum()), dtype=bool)
    head_u, head_v = head_u[not_loop], head_v[not_loop]

    a = np.minimum(ui, vi).astype(np.int64)
    b = np.maximum(ui, vi).astype(np.int64)
    uniq_key, pair = np.unique(a * n + b, return_inverse=True)
    n_pair = len(uniq_key)

    ls_w = np.full(n_pair, np.inf)
    np.minimum.at(ls_w, pair[is_ls], length[is_ls])
    hop_w = np.full(n_pair, np.inf)
    np.minimum.at(hop_w, pair[is_hop], length[is_hop] + SIGNAL_HOP_PENALTY_M)
    corr_w = np.full(n_pair, np.inf)
    np.minimum.at(corr_w, pair[is_corr], length[is_corr])
    street_w = np.full(n_pair, np.inf)
    np.minimum.at(street_w, pair[is_street], length[is_street])
    base_w = np.minimum(ls_w, hop_w)
    base_w[~np.isfinite(base_w)] = _BIG
    any_w = np.minimum(ls_w, street_w)
    any_w[~np.isfinite(any_w)] = _BIG

    pairs_of_corr = pd.Series(pair[is_corr]).groupby(e_corr[is_corr]).unique().to_dict()
    valid_ck = pd.Series(e_ckey).str.len() >= 2
    pairs_of_ckey = pd.Series(pair[valid_ck.to_numpy()]).groupby(e_ckey[valid_ck.to_numpy()]).unique().to_dict()

    # Street edges touching each node, for walking straight on along the street
    st_idx = np.flatnonzero(is_street)
    inc_node = np.concatenate([ui[st_idx], vi[st_idx]])
    inc_edge = np.concatenate([st_idx, st_idx])
    order = np.argsort(inc_node, kind="stable")
    inc_node, inc_edge = inc_node[order], inc_edge[order]
    inc_ptr = np.searchsorted(inc_node, np.arange(n + 1))

    def _leaving(k: int, node: int) -> float:
        return float(head_u[k] if ui[k] == node else head_v[k])

    def _run_along_street(node: int) -> tuple[int, float, list[int], list[int]]:
        """Walk outward from ``in_s`` starting at ``node``, going straight on at each junction."""
        here = inc_edge[inc_ptr[node]:inc_ptr[node + 1]]
        own = [int(k) for k in here if in_s[k]]
        if not own:
            return node, 0.0, [], [node]
        k0 = max(own, key=lambda k: length[k])
        heading = (_leaving(k0, node) + 180.0) % 360.0
        total, used, cur, passed = 0.0, [], node, [node]
        while total < DETOUR_RUNUP_M:
            best_k, best_turn = -1, STRAIGHT_ON_MAX_TURN_DEG
            for k in inc_edge[inc_ptr[cur]:inc_ptr[cur + 1]]:
                k = int(k)
                if in_s[k] or k in used:
                    continue
                turn = abs((_leaving(k, cur) - heading + 180.0) % 360.0 - 180.0)
                if turn <= best_turn:
                    best_k, best_turn = k, turn
            if best_k < 0:
                break
            used.append(best_k)
            total += float(length[best_k])
            nxt = int(vi[best_k] if ui[best_k] == cur else ui[best_k])
            heading = (_leaving(best_k, nxt) + 180.0) % 360.0
            cur = nxt
            passed.append(cur)
        return cur, total, used, passed

    def _to_dense_nodes(nids: list[int]) -> list[int]:
        out: list[int] = []
        for nid in nids:
            if nid < 0:
                continue
            idx = int(np.searchsorted(node_ids, nid))
            if idx < n and int(node_ids[idx]) == nid and idx not in out:
                out.append(idx)
        return out

    # Pre-build sparse CSR matrices and pair -> data-slot indices so each segment mutates/restores only ~200 pairs
    pa = (uniq_key // n).astype(np.int64)
    pb = (uniq_key % n).astype(np.int64)
    tag = np.arange(1, n_pair + 1, dtype=np.float64)
    mat_tpl = csr_matrix(
        (np.concatenate([tag, tag]), (np.concatenate([pa, pb]), np.concatenate([pb, pa]))),
        shape=(n, n),
    )
    pos_pair = mat_tpl.data.astype(np.int64) - 1
    order_p = np.argsort(pos_pair, kind="stable")
    p_slot0 = order_p[0::2]
    p_slot1 = order_p[1::2]

    # Incident pairs per node, for fast junction-edge lookup along a corridor
    np_node = np.concatenate([pa, pb])
    np_pair = np.concatenate([np.arange(n_pair, dtype=np.int64), np.arange(n_pair, dtype=np.int64)])
    np_other = np.concatenate([pb, pa])
    np_ord = np.argsort(np_node, kind="stable")
    np_node, np_pair, np_other = np_node[np_ord], np_pair[np_ord], np_other[np_ord]
    np_ptr = np.searchsorted(np_node, np.arange(n + 1))

    mat_route = mat_tpl.copy()
    mat_route.data[:] = base_w[pos_pair]
    cur_w = base_w.copy()

    mat_any = mat_tpl.copy()
    mat_any.data[:] = any_w[pos_pair]

    straight_base_w = np.minimum(_BIG, 2.2 * any_w)
    mat_straight = mat_tpl.copy()
    mat_straight.data[:] = straight_base_w[pos_pair]
    on_corridor_node = np.zeros(n, dtype=bool)

    def _set_data(m_data: np.ndarray, idx: np.ndarray, vals: np.ndarray) -> None:
        if len(idx):
            m_data[p_slot0[idx]] = vals
            m_data[p_slot1[idx]] = vals

    empty_i64 = np.empty(0, dtype=np.int64)

    for s in range(n_seg):
        seg_ca_raw, seg_cb_raw = seg_end_clusters[s]
        seg_ca = _to_dense_nodes(seg_ca_raw)
        seg_cb = _to_dense_nodes(seg_cb_raw)
        if not seg_ca or not seg_cb:
            continue
        if len(seg_ca) == 1 and len(seg_cb) == 1 and seg_ca[0] == seg_cb[0]:
            alt_extra[s], alt_cutoff[s] = 0.0, False
            ride_extra[s], ride_cutoff[s] = 0.0, False
            continue

        # Build ~1-mile corridor window [lo..hi] around segment s
        lo = hi = s
        added = 0.0
        while lo > 0 and seg_corridor[lo - 1] == seg_corridor[s] and added < RIDE_EXTEND_M:
            lo -= 1
            added += seg_direct_m[lo]
        added = 0.0
        while hi < n_seg - 1 and seg_corridor[hi + 1] == seg_corridor[s] and added < RIDE_EXTEND_M:
            hi += 1
            added += seg_direct_m[hi]

        if hi > lo:
            lo_ends = [_to_dense_nodes(seg_end_clusters[lo][0]), _to_dense_nodes(seg_end_clusters[lo][1])]
            hi_ends = [_to_dense_nodes(seg_end_clusters[hi][0]), _to_dense_nodes(seg_end_clusters[hi][1])]
            best_gap = -1.0
            outer_ca, outer_cb = seg_ca, seg_cb
            for cand_a in lo_ends:
                for cand_b in hi_ends:
                    if not cand_a or not cand_b:
                        continue
                    aid, bid = int(node_ids[cand_a[0]]), int(node_ids[cand_b[0]])
                    if aid == bid or aid not in node_xy or bid not in node_xy:
                        continue
                    g = math.hypot(node_xy[aid][0] - node_xy[bid][0], node_xy[aid][1] - node_xy[bid][1])
                    if g > best_gap:
                        best_gap = g
                        outer_ca, outer_cb = cand_a, cand_b
            if best_gap <= 0:
                lo = hi = s
                outer_ca, outer_cb = seg_ca, seg_cb
        else:
            outer_ca, outer_cb = seg_ca, seg_cb

        # Align local segment clusters (seg_ca, seg_cb) to outer (outer_ca, outer_cb) sides
        oa_xy = node_xy[int(node_ids[outer_ca[0]])]
        ob_xy = node_xy[int(node_ids[outer_cb[0]])]
        sa_xy = node_xy[int(node_ids[seg_ca[0]])]
        sb_xy = node_xy[int(node_ids[seg_cb[0]])]
        if (
            math.hypot(sb_xy[0] - oa_xy[0], sb_xy[1] - oa_xy[1]) + math.hypot(sa_xy[0] - ob_xy[0], sa_xy[1] - ob_xy[1])
            < math.hypot(sa_xy[0] - oa_xy[0], sa_xy[1] - oa_xy[1]) + math.hypot(sb_xy[0] - ob_xy[0], sb_xy[1] - ob_xy[1])
        ):
            seg_ca, seg_cb = seg_cb, seg_ca

        ride_closed[s] = float(sum(seg_direct_m[lo:hi + 1]))

        rows_seg = row_of_edge[seg_edge_ids[s]]
        rows_seg = rows_seg[rows_seg >= 0]
        ps_seg = np.unique(pair[rows_seg]) if len(rows_seg) else empty_i64
        seg_closed_w = np.where(np.isfinite(ls_w[ps_seg]), ls_w[ps_seg], _BIG) if len(ps_seg) else np.empty(0)

        ride_eids = np.concatenate([seg_edge_ids[i] for i in range(lo, hi + 1)]) if hi > lo else seg_edge_ids[s]
        rows_ride = row_of_edge[ride_eids]
        rows_ride = rows_ride[rows_ride >= 0]
        ps_ride = np.unique(pair[rows_ride]) if len(rows_ride) else empty_i64
        ride_closed_w = np.where(np.isfinite(ls_w[ps_ride]), ls_w[ps_ride], _BIG) if len(ps_ride) else np.empty(0)

        # 1. Walk outward up to DETOUR_RUNUP_M from outer ends (with E_ride marked in_s)
        in_s[rows_ride] = True
        walks_a: list[tuple[int, float]] = []
        walks_b: list[tuple[int, float]] = []
        outer_used_list: list[int] = []
        outer_src_a_set: list[int] = []
        outer_src_b_set: list[int] = []

        for nd_a in outer_ca:
            if DETOUR_RUNUP_M > 0:
                ia_end, run_a, u_a, pass_a = _run_along_street(nd_a)
            else:
                ia_end, run_a, u_a, pass_a = nd_a, 0.0, [], [nd_a]
            walks_a.append((ia_end, run_a))
            outer_used_list.extend(u_a)
            for p_nd in pass_a:
                if p_nd not in outer_src_a_set:
                    outer_src_a_set.append(p_nd)

        for nd_b in outer_cb:
            if DETOUR_RUNUP_M > 0:
                ib_end, run_b, u_b, pass_b = _run_along_street(nd_b)
            else:
                ib_end, run_b, u_b, pass_b = nd_b, 0.0, [], [nd_b]
            walks_b.append((ib_end, run_b))
            outer_used_list.extend(u_b)
            for p_nd in pass_b:
                if p_nd not in outer_src_b_set:
                    outer_src_b_set.append(p_nd)
        in_s[rows_ride] = False

        # 2. Walk outward up to DETOUR_RUNUP_M from segment s's own ends (with only E_seg marked in_s)
        in_s[rows_seg] = True
        local_used_list: list[int] = []
        local_src_a_set: list[int] = []
        local_src_b_set: list[int] = []
        for nd_a in seg_ca:
            if DETOUR_RUNUP_M > 0:
                _, _, lu_a, lpass_a = _run_along_street(nd_a)
            else:
                lu_a, lpass_a = [], [nd_a]
            local_used_list.extend(lu_a)
            for p_nd in lpass_a:
                if p_nd not in local_src_a_set:
                    local_src_a_set.append(p_nd)
        for nd_b in seg_cb:
            if DETOUR_RUNUP_M > 0:
                _, _, lu_b, lpass_b = _run_along_street(nd_b)
            else:
                lu_b, lpass_b = [], [nd_b]
            local_used_list.extend(lu_b)
            for p_nd in lpass_b:
                if p_nd not in local_src_b_set:
                    local_src_b_set.append(p_nd)
        in_s[rows_seg] = False

        # Include intermediate corridor nodes on Side A (lo..s-1) and Side B (s+1..hi) outside E_seg interior
        seg_interior = (set(ui[rows_seg].tolist()) | set(vi[rows_seg].tolist())) if len(rows_seg) else set()
        seg_a_excl = seg_interior - set(seg_ca)
        seg_b_excl = seg_interior - set(seg_cb)
        for i_nb in range(lo, s):
            r_nb = row_of_edge[seg_edge_ids[i_nb]]
            r_nb = r_nb[r_nb >= 0]
            for nd_nb in set(ui[r_nb].tolist()) | set(vi[r_nb].tolist()):
                if nd_nb not in seg_a_excl and nd_nb not in local_src_a_set:
                    local_src_a_set.append(nd_nb)
        for i_nb in range(s + 1, hi + 1):
            r_nb = row_of_edge[seg_edge_ids[i_nb]]
            r_nb = r_nb[r_nb >= 0]
            for nd_nb in set(ui[r_nb].tolist()) | set(vi[r_nb].tolist()):
                if nd_nb not in seg_b_excl and nd_nb not in local_src_b_set:
                    local_src_b_set.append(nd_nb)

        pr_outer = np.unique(pair[np.asarray(outer_used_list, dtype=np.int64)]) if outer_used_list else empty_i64
        pr_local = np.unique(pair[np.asarray(local_used_list, dtype=np.int64)]) if local_used_list else empty_i64
        if len(pr_local) and len(ps_seg):
            pr_local = np.setdiff1d(pr_local, ps_seg, assume_unique=True)

        # 3. Exact along-street open baseline distance & carriageway pairing (ia_k <-> ib_m)
        pc = pairs_of_corr.get(seg_corridor[s], empty_i64)
        pck = pairs_of_ckey.get(seg_corridor_key[s], empty_i64)
        st_pairs_parts = [arr for arr in (pc, pck, ps_ride, pr_outer, pr_local) if len(arr)]
        st_pairs = np.unique(np.concatenate(st_pairs_parts)) if st_pairs_parts else empty_i64
        st_nodes = np.unique(np.concatenate([
            pa[st_pairs], pb[st_pairs],
            np.asarray(outer_src_a_set + outer_src_b_set, dtype=np.int64),
        ])) if len(st_pairs) else np.asarray(outer_src_a_set + outer_src_b_set, dtype=np.int64)
        on_corridor_node[st_nodes] = True
        junc_list: list[np.ndarray] = []
        for u_nd in st_nodes:
            sl_p = np_pair[np_ptr[u_nd]:np_ptr[u_nd + 1]]
            sl_o = np_other[np_ptr[u_nd]:np_ptr[u_nd + 1]]
            keep_j = on_corridor_node[sl_o]
            if keep_j.any():
                junc_list.append(sl_p[keep_j])
        on_corridor_node[st_nodes] = False
        if junc_list:
            st_all = np.unique(np.concatenate([st_pairs] + junc_list))
        else:
            st_all = st_pairs

        _set_data(mat_straight.data, st_all, any_w[st_all])
        uniq_ia: list[int] = []
        for ia_end, _ in walks_a:
            if ia_end not in uniq_ia:
                uniq_ia.append(ia_end)
        uniq_ib: list[int] = []
        for ib_end, _ in walks_b:
            if ib_end not in uniq_ib:
                uniq_ib.append(ib_end)

        nom_span = ride_closed[s] + 2.0 * DETOUR_RUNUP_M
        d_st = np.atleast_2d(
            dijkstra(mat_straight, directed=True, indices=uniq_ia, limit=max(2500.0, 3.0 * nom_span))
        )
        _set_data(mat_straight.data, st_all, straight_base_w[st_all])

        # Pair each carriageway start ia with its matching carriageway end ib (and vice versa)
        matched_trips: list[tuple[int, int, float]] = []
        seen_pairs: set[tuple[int, int]] = set()
        run_a_by_ia = {ia_e: ra for ia_e, ra in reversed(walks_a)}
        run_b_by_ib = {ib_e: rb for ib_e, rb in reversed(walks_b)}

        for ki, ia_e in enumerate(uniq_ia):
            best_ib, best_d = -1, np.inf
            for ib_e in uniq_ib:
                val = float(d_st[ki, ib_e])
                if val < best_d:
                    best_d, best_ib = val, ib_e
            if best_ib >= 0:
                st_len = best_d if np.isfinite(best_d) else (run_a_by_ia[ia_e] + ride_closed[s] + run_b_by_ib[best_ib])
                matched_trips.append((ia_e, best_ib, st_len))
                seen_pairs.add((ia_e, best_ib))

        for ib_e in uniq_ib:
            best_ki, best_d = -1, np.inf
            for ki, ia_e in enumerate(uniq_ia):
                val = float(d_st[ki, ib_e])
                if val < best_d:
                    best_d, best_ki = val, ki
            if best_ki >= 0:
                ia_e = uniq_ia[best_ki]
                if (ia_e, ib_e) not in seen_pairs:
                    st_len = best_d if np.isfinite(best_d) else (run_a_by_ia[ia_e] + ride_closed[s] + run_b_by_ib[ib_e])
                    matched_trips.append((ia_e, ib_e, st_len))
                    seen_pairs.add((ia_e, ib_e))

        if not matched_trips:
            ia0, ib0 = uniq_ia[0], uniq_ib[0]
            matched_trips.append((ia0, ib0, run_a_by_ia[ia0] + ride_closed[s] + run_b_by_ib[ib0]))

        if any(ia_e == ib_e for ia_e, ib_e, _ in matched_trips):
            alt_extra[s], alt_cutoff[s] = 0.0, False
            ride_extra[s], ride_cutoff[s] = 0.0, False
            continue

        # 4. Build Longer-Ride graph w_ride (E_ride closed) via sparse updates on cur_w & mat_route
        touched_list: list[np.ndarray] = []

        def _lower_w(idx: np.ndarray, vals: np.ndarray) -> None:
            if len(idx):
                nv = np.minimum(cur_w[idx], vals)
                cur_w[idx] = nv
                _set_data(mat_route.data, idx, nv)
                touched_list.append(idx)

        def _assign_w(idx: np.ndarray, vals: np.ndarray) -> None:
            if len(idx):
                cur_w[idx] = vals
                _set_data(mat_route.data, idx, vals)
                touched_list.append(idx)

        if len(pc):
            _lower_w(pc, corr_w[pc])
        if len(pr_outer):
            _lower_w(pr_outer, street_w[pr_outer])

        area_ride_idx = empty_i64
        reach_ride = 0.0
        if DETOUR_ACCESS_M > 0:
            _set_data(mat_any.data, ps_ride, ride_closed_w)
            from_oa = dijkstra(mat_any, directed=True, indices=outer_src_a_set, limit=2.35 * DETOUR_ACCESS_M, min_only=True)
            around_ride = float(np.min(from_oa[outer_src_b_set]))
            reach_ride = min(DETOUR_ACCESS_M, 0.45 * around_ride) if np.isfinite(around_ride) else DETOUR_ACCESS_M
            from_ob = dijkstra(mat_any, directed=True, indices=outer_src_b_set, limit=reach_ride, min_only=True)
            _set_data(mat_any.data, ps_ride, any_w[ps_ride])
            near_oa = from_oa <= reach_ride
            near_ob = from_ob <= reach_ride
            area_ride_idx = np.flatnonzero((near_oa[pa] & near_oa[pb]) | (near_ob[pa] & near_ob[pb]))
            _lower_w(area_ride_idx, any_w[area_ride_idx])

        _assign_w(ps_ride, ride_closed_w)

        # Evaluate longer-ride closure detour across matched carriageway trip(s)
        trip_ias = sorted({ia_e for ia_e, _, _ in matched_trips})
        ia_pos = {ia_e: i for i, ia_e in enumerate(trip_ias)}
        max_limit = max(st_l for _, _, st_l in matched_trips) + DETOUR_CAP_M
        d_ride_mat = np.atleast_2d(dijkstra(mat_route, directed=True, indices=trip_ias, limit=max_limit))

        best_ride_extra = DETOUR_CAP_M
        found_ride = False
        for ia_e, ib_e, st_l in matched_trips:
            d_val = float(d_ride_mat[ia_pos[ia_e], ib_e])
            lim_i = st_l + DETOUR_CAP_M
            if np.isfinite(d_val) and d_val <= lim_i:
                ex = max(0.0, d_val - st_l)
                if not found_ride or ex < best_ride_extra:
                    best_ride_extra = ex
                    found_ride = True
        if found_ride:
            ride_extra[s] = best_ride_extra
            ride_cutoff[s] = False

        # 5. Relax w_ride -> w_seg (w_seg <= w_ride on every edge!) by re-opening E_ride \ E_seg and adding local access
        rem_ride = np.setdiff1d(ps_ride, ps_seg, assume_unique=True) if len(ps_ride) else empty_i64
        if len(rem_ride):
            reopen_w = np.minimum(base_w[rem_ride], corr_w[rem_ride])
            _assign_w(rem_ride, reopen_w)
            if len(pr_outer):
                _lower_w(pr_outer, street_w[pr_outer])
            if len(area_ride_idx):
                _lower_w(area_ride_idx, any_w[area_ride_idx])

        if len(pr_local):
            _lower_w(pr_local, street_w[pr_local])

        if DETOUR_ACCESS_M > 0:
            _set_data(mat_any.data, ps_seg, seg_closed_w)
            from_la = dijkstra(mat_any, directed=True, indices=local_src_a_set, limit=2.35 * DETOUR_ACCESS_M, min_only=True)
            from_lb = dijkstra(mat_any, directed=True, indices=local_src_b_set, limit=2.35 * DETOUR_ACCESS_M, min_only=True)
            _set_data(mat_any.data, ps_seg, any_w[ps_seg])

            d_la_lb = float(np.min(from_la[local_src_b_set]))
            d_la_ob = float(np.min(from_la[outer_src_b_set]))
            d_lb_oa = float(np.min(from_lb[outer_src_a_set]))

            reach_la = DETOUR_ACCESS_M
            if np.isfinite(d_la_lb):
                reach_la = min(reach_la, 0.45 * d_la_lb)
            if np.isfinite(d_la_ob):
                reach_la = min(reach_la, max(0.0, 0.90 * d_la_ob - reach_ride))

            reach_lb = DETOUR_ACCESS_M
            if np.isfinite(d_la_lb):
                reach_lb = min(reach_lb, 0.45 * d_la_lb)
            if np.isfinite(d_lb_oa):
                reach_lb = min(reach_lb, max(0.0, 0.90 * d_lb_oa - reach_ride))

            near_la = from_la <= reach_la
            near_lb = from_lb <= reach_lb
            area_local_idx = np.flatnonzero((near_la[pa] & near_la[pb]) | (near_lb[pa] & near_lb[pb]))
            _lower_w(area_local_idx, any_w[area_local_idx])

        _assign_w(ps_seg, seg_closed_w)

        d_seg_mat = np.atleast_2d(dijkstra(mat_route, directed=True, indices=trip_ias, limit=max_limit))
        best_seg_extra = DETOUR_CAP_M
        found_seg = False
        for ia_e, ib_e, st_l in matched_trips:
            d_val = float(d_seg_mat[ia_pos[ia_e], ib_e])
            lim_i = st_l + DETOUR_CAP_M
            if np.isfinite(d_val) and d_val <= lim_i:
                ex = max(0.0, d_val - st_l)
                if not found_seg or ex < best_seg_extra:
                    best_seg_extra = ex
                    found_seg = True
        if found_seg:
            alt_extra[s] = best_seg_extra
            alt_cutoff[s] = False

        # Restore cur_w and mat_route back to base_w
        if touched_list:
            t_all = np.unique(np.concatenate(touched_list))
            cur_w[t_all] = base_w[t_all]
            _set_data(mat_route.data, t_all, base_w[t_all])

    assert bool(np.all(alt_extra <= ride_extra + 1e-6)), "Monotonicity violated: alt_extra > ride_extra"
    assert bool(np.all((~alt_cutoff) | ride_cutoff)), "Cutoff monotonicity violated: alt_cutoff & ~ride_cutoff"
    alt_route = direct + alt_extra
    return alt_route, alt_extra, alt_cutoff, ride_closed, ride_extra, ride_cutoff


def run_segment_grid_scoring(
    cfg: StudyConfig,
    *,
    target_bin_m: float = 500.0,
    min_tail_m: float = 140.0,
    comp_break_m: float = 400.0,
) -> dict[str, Path]:
    """Build and score uniform ~3-4 block high-stress city street segments across ALL of Austin."""
    out_dir = cfg.outputs_dir / "segment_grid"
    out_dir.mkdir(parents=True, exist_ok=True)
    pub_dir = cfg.outputs_dir / "public_map"
    pub_dir.mkdir(parents=True, exist_ok=True)

    print("\n[SegmentGrid] Loading master Austin network & Built-Today status...")
    all_edges = gpd.read_parquet(cfg.outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet").to_crs(cfg.metric_crs)
    nodes_gdf = gpd.read_parquet(cfg.processed_dir / "austin_network_nodes.parquet").to_crs(cfg.metric_crs)

    print("  [1/6] Indexing cross-streets & Built-Today low-stress Graph A (islands + detour graph)...")
    node_cross = _build_node_cross_streets(all_edges)
    node_to_island, island_activity, ls_tree, ls_isl = _build_low_stress_islands(all_edges, nodes_gdf, cfg)
    node_xy_map = {
        int(nid): (float(x), float(y))
        for nid, x, y in zip(nodes_gdf["node_id"], nodes_gdf.geometry.x, nodes_gdf.geometry.y)
    }

    # Filter to ALL Austin Full Purpose HIGH-STRESS TODAY city streets (EXCLUDING freeways & highway frontage roads!)
    exclude_hwy = {
        "motorway", "motorway_link", "trunk", "trunk_link",
        "service", "footway", "path", "cycleway", "track", "steps", "pedestrian",
    }
    hs = all_edges[
        (all_edges["in_austin_fp"])
        & (all_edges["lts_built_today"] >= 3)
        & (~all_edges["highway"].isin(exclude_hwy))
    ].copy()

    hs["raw_name"] = (
        hs["name"]
        .fillna(hs["ctn_full_street_name"])
        .fillna(hs["coa_full_street_name"])
        .fillna(hs["ref"])
        .fillna("")
        .astype(str)
    )
    hs["short_name"] = hs["raw_name"].map(_short_street)
    hs["corridor_key"] = hs["raw_name"].map(_canonical_corridor_key)
    hs = hs[hs["corridor_key"].str.len() >= 2].copy()

    # Remove ALL TxDOT freeway frontage / service roads cleanly!
    is_frontage = hs["short_name"].map(lambda s: bool(_FRONTAGE_RE.search(s)))
    n_dropped_frontage = int(is_frontage.sum())
    hs = hs[~is_frontage].copy().reset_index(drop=True)
    print(f"  [2/6] Excluded {n_dropped_frontage:,} highway frontage/service road edges -> slicing {len(hs):,} city street edges into ~{target_bin_m:.0f}m segments...")

    cent = hs.geometry.centroid
    hs["mx"] = cent.x.to_numpy()
    hs["my"] = cent.y.to_numpy()

    barriers = gpd.read_parquet(cfg.outputs_dir / "missing_links" / "barrier_crossing_hotspots.parquet").to_crs(cfg.metric_crs)
    bar_xy = np.column_stack([barriers.geometry.centroid.x.to_numpy(), barriers.geometry.centroid.y.to_numpy()])
    bar_pairs = barriers["n_severed_pairs"].to_numpy(dtype=np.float64)
    bar_tree = cKDTree(bar_xy)

    bg_prop = gpd.read_parquet(cfg.outputs_dir / "propensity_variant" / "neighborhood_cycling_propensity.parquet").to_crs(cfg.metric_crs)

    segment_records = []
    seg_geoms = []
    seg_edge_ids: list[np.ndarray] = []
    seg_corridor: list[int] = []
    seg_corridor_key: list[str] = []
    seg_end_clusters: list[tuple[list[int], list[int]]] = []
    seg_direct_m: list[float] = []
    corridor_edge_ids: dict[int, np.ndarray] = {}
    seg_counter = 0

    for ckey, grp in hs.groupby("corridor_key", sort=False):
        if grp["corridor_miles"].sum() < 0.04:
            continue
        display_name = grp["short_name"].mode().iloc[0]
        pts = grp[["mx", "my"]].to_numpy()
        n_g = len(grp)

        if n_g == 1:
            comp_labels = np.array([0])
        else:
            tree = cKDTree(pts)
            pairs = tree.query_pairs(r=comp_break_m, output_type="ndarray")
            if len(pairs) == 0:
                comp_labels = np.arange(n_g)
            else:
                adj = csr_matrix(
                    (np.ones(len(pairs), dtype=np.int8), (pairs[:, 0], pairs[:, 1])),
                    shape=(n_g, n_g),
                )
                adj = adj + adj.T
                _, comp_labels = connected_components(adj, directed=False)

        for comp_id in np.unique(comp_labels):
            sub = grp.iloc[np.where(comp_labels == comp_id)[0]].copy()
            if sub["corridor_miles"].sum() < 0.04:
                continue
            corridor_uid = len(corridor_edge_ids)
            corridor_edge_ids[corridor_uid] = sub["edge_id"].to_numpy(dtype=np.int64)

            sub_pts = sub[["mx", "my"]].to_numpy()
            if len(sub) == 1:
                proj_t = np.array([0.0])
                axis_vec = np.array([1.0, 0.0])
            else:
                centered = sub_pts - sub_pts.mean(axis=0)
                _, _, vt = np.linalg.svd(centered, full_matrices=False)
                axis_vec = vt[0]
                if abs(axis_vec[1]) >= abs(axis_vec[0]):
                    if axis_vec[1] < 0:
                        axis_vec = -axis_vec
                else:
                    if axis_vec[0] < 0:
                        axis_vec = -axis_vec
                proj_t = centered @ axis_vec

            t_min = float(proj_t.min())
            t_rel = proj_t - t_min
            span_m = float(t_rel.max())

            if EQUAL_LENGTH_BINS:
                # Cut the street into equal pieces as close to target_bin_m as possible, so no short
                # leftover piece is scored against full-length neighbours
                n_bins = max(1, int(round((span_m + 1.0) / target_bin_m)))
                bin_w = (span_m + 1.0) / n_bins
            else:
                n_bins = max(1, int(math.ceil((span_m + 1.0) / target_bin_m)))
                bin_w = target_bin_m
            bins = np.floor(t_rel / bin_w).astype(int)
            bins = np.clip(bins, 0, n_bins - 1)
            if n_bins >= 2 and not EQUAL_LENGTH_BINS:
                last_mask = bins == (n_bins - 1)
                if last_mask.any():
                    tail_span = float(t_rel[last_mask].max() - t_rel[last_mask].min())
                    if tail_span < min_tail_m and sub.iloc[np.where(last_mask)[0]]["corridor_miles"].sum() < 0.12:
                        bins[last_mask] = n_bins - 2

            sub["bin_id"] = bins
            sub["t_rel"] = t_rel

            for b_id, bgrp in sub.groupby("bin_id", sort=True):
                c_miles = float(bgrp["corridor_miles"].sum())
                if c_miles < 0.04:
                    continue

                seg_counter += 1
                b_nodes = np.unique(np.concatenate([bgrp["u"].to_numpy(dtype=np.int64), bgrp["v"].to_numpy(dtype=np.int64)]))
                node_t = []
                for nid in b_nodes:
                    xy = node_xy_map.get(int(nid))
                    if xy is None:
                        continue
                    t_val = float((np.array(xy) - sub_pts.mean(axis=0)) @ axis_vec)
                    cands = [nm for _, nm in node_cross.get(int(nid), []) if _canonical_corridor_key(nm) != ckey]
                    best_x = cands[0] if cands else ""
                    node_t.append((t_val, int(nid), best_x, xy[0], xy[1]))
                node_t.sort(key=lambda x: x[0])

                start_cross = next((x[2] for x in node_t if x[2]), "")
                end_cross = next((x[2] for x in reversed(node_t) if x[2] and x[2] != start_cross), "")

                if start_cross and end_cross:
                    seg_label = f"{display_name} ({start_cross} to {end_cross})"
                elif start_cross:
                    seg_label = f"{display_name} (near {start_cross})"
                else:
                    seg_label = f"{display_name} (Segment {int(b_id)+1})"

                # End-node clusters and carriageway along-street length for the paired closure-detour test
                if len(node_t) >= 2:
                    cl_a, cl_b, direct_span = _segment_end_clusters_and_span(
                        bgrp, sub[sub["bin_id"] != b_id], node_t, c_miles
                    )
                    seg_end_clusters.append((cl_a, cl_b))
                else:
                    direct_span = c_miles * 1609.344
                    only_nid = [int(node_t[0][1])] if len(node_t) == 1 else []
                    seg_end_clusters.append((only_nid, only_nid))
                seg_edge_ids.append(bgrp["edge_id"].to_numpy(dtype=np.int64))
                seg_corridor.append(corridor_uid)
                seg_corridor_key.append(ckey)
                seg_direct_m.append(direct_span)

                # 5 Mutually Exclusive Plan/Delivery Categories
                w_len = bgrp["length_m"].to_numpy(dtype=np.float64)
                w_tot = max(1.0, float(w_len.sum()))
                ph_s = bgrp["moped_phase"].fillna("").astype(str)
                frac_const = float(w_len[ph_s == "Construction"].sum()) / w_tot
                frac_active = float(w_len[ph_s == "Active"].sum()) / w_tot
                frac_pot = float(w_len[(ph_s == "Potential") | (bgrp["is_planned_aaa"].fillna(False))].sum()) / w_tot
                frac_plan_ls = float(w_len[bgrp["lts_planned"] <= 2].sum()) / w_tot

                if frac_const >= 0.35:
                    plan_status = "Under Construction"
                elif frac_active >= 0.35:
                    plan_status = "Active / In Design"
                elif frac_pot >= 0.35:
                    plan_status = "Unfunded AAA Priority"
                elif frac_plan_ls >= 0.35:
                    plan_status = "In Bike Plan (Not on AAA List)"
                else:
                    plan_status = "Not in Bike Plan"

                p_raw = bgrp["moped_project_name"].fillna("").astype(str).str.strip()
                p_valid = p_raw != ""
                proj_nm = ""
                if p_valid.any():
                    p_by_len = pd.Series(w_len[p_valid]).groupby(p_raw[p_valid].to_numpy()).sum().sort_values(ascending=False)
                    non_umb = p_by_len[~p_by_len.index.map(is_umbrella_project)]
                    if len(non_umb) > 0 and float(non_umb.iloc[0]) >= 0.35 * w_tot:
                        proj_nm = str(non_umb.index[0])
                    elif float(p_by_len.iloc[0]) >= 0.35 * w_tot:
                        proj_nm = str(p_by_len.index[0])
                rec_f = bgrp["ctn_rec_bicycle_facility"].dropna().astype(str)
                rec_f = rec_f[rec_f.str.len() > 0]
                rec_fac = rec_f.mode().iloc[0] if len(rec_f) else ""
                fac_today = bgrp["prior_facility_clean"].mode().iloc[0] if len(bgrp["prior_facility_clean"].dropna()) else "No Bike Facility"
                agency_s = bgrp["ctn_maintenance_agency"].fillna("City of Austin").astype(str)
                is_txdot = bool(agency_s.str.contains("TXDOT", case=False).any())
                dist_s = bgrp["council_district"].dropna()
                dist_num = int(dist_s.mode().iloc[0]) if len(dist_s) else 0

                # Built-Today Island Bridging
                touched_islands = set()
                for nid in b_nodes:
                    if int(nid) in node_to_island:
                        touched_islands.add(node_to_island[int(nid)])
                seg_pts = np.array([node_xy_map[int(nid)] for nid in b_nodes if int(nid) in node_xy_map])
                if len(seg_pts) > 0:
                    for idxs in ls_tree.query_ball_point(seg_pts, r=35.0):
                        for idx in idxs:
                            touched_islands.add(int(ls_isl[idx]))

                islands_bridged, unlocked_act = _bridged_islands(touched_islands, island_activity)

                geom_u = bgrp.geometry.union_all()
                if isinstance(geom_u, shapely.MultiLineString):
                    geom_u = linemerge(geom_u)
                gc = geom_u.centroid
                b_hits = bar_tree.query_ball_point([gc.x, gc.y], r=250.0)
                bar_relieved = float(bar_pairs[b_hits].sum()) if b_hits else 0.0

                # Demand, Safety (Bike/Ped-Only vs. All-Crash), Speed & Equity
                blk_commute = float(bgrp["today_blocked_commute_3mi"].quantile(0.85))
                all_commute = float(bgrp["latent_commute_3mi"].quantile(0.85))
                everyday_3mi = float(bgrp["latent_everyday_3mi"].quantile(0.85))
                latent_sc = float(bgrp["latent_demand_score"].quantile(0.85))

                vz_ksi = float(bgrp["vz_total_ksi"].sum())
                ped_bike_ksi = float(bgrp["vz_bike_micro_ksi"].sum() + bgrp["vz_ped_ksi"].sum())
                ksi_per_mi = vz_ksi / max(0.15, c_miles)
                pb_ksi_per_mi = ped_bike_ksi / max(0.15, c_miles)
                any_hin = bool(bgrp["is_hin_combined"].fillna(False).any())
                any_hin_bp = bool((bgrp["is_hin_bicycle"].fillna(False) | bgrp["is_hin_pedestrian"].fillna(False)).any())
                max_mph = float(bgrp["effective_speed_mph"].max()) if bgrp["effective_speed_mph"].notna().any() else 35.0
                obs_mph = float(bgrp["obs_allspeed"].max()) if bgrp["obs_allspeed"].notna().any() else np.nan
                zveh = float(bgrp["zero_veh_share"].mean()) if bgrp["zero_veh_share"].notna().any() else 0.0
                med_inc = float(bgrp["median_hh_income"].median()) if bgrp["median_hh_income"].notna().any() else np.nan
                lts_med = int(round(float(bgrp["lts_built_today"].median())))

                seg_geoms.append(geom_u)
                segment_records.append({
                    "segment_id": f"SEG-{seg_counter:04d}",
                    "segment_label": seg_label,
                    "street_name": display_name,
                    "start_cross": start_cross,
                    "end_cross": end_cross,
                    "council_district": dist_num,
                    "corridor_miles": round(c_miles, 2),
                    "n_edges": int(len(bgrp)),
                    "plan_status": plan_status,
                    "project_name": proj_nm,
                    "rec_facility": rec_fac,
                    "facility_today": str(fac_today),
                    "lts_today": lts_med,
                    "is_txdot": is_txdot,
                    "islands_bridged_today": int(islands_bridged),
                    "unlocked_pop_jobs_today": round(unlocked_act, 0),
                    "barrier_pairs_relieved": round(bar_relieved, 0),
                    "blocked_commute_3mi": round(blk_commute, 1),
                    "latent_commute_3mi": round(all_commute, 1),
                    "everyday_3mi": round(everyday_3mi, 1),
                    "latent_demand_score": round(latent_sc, 1),
                    "vz_ksi": int(round(vz_ksi)),
                    "ped_bike_ksi": int(round(ped_bike_ksi)),
                    "ksi_per_mile": round(ksi_per_mi, 1),
                    "ped_bike_ksi_per_mile": round(pb_ksi_per_mi, 1),
                    "any_hin": any_hin,
                    "any_hin_bikeped": any_hin_bp,
                    "posted_mph": round(max_mph, 0),
                    "obs_mph": round(obs_mph, 1) if pd.notna(obs_mph) else np.nan,
                    "zero_veh_share": round(zveh, 4),
                    "median_hh_income": round(med_inc, 0) if pd.notna(med_inc) else np.nan,
                })

    seg_gdf = gpd.GeoDataFrame(segment_records, geometry=seg_geoms, crs=cfg.metric_crs)
    # Which network edges make up each segment (used by later analyses, e.g. ride roles)
    seg_edge_map = pd.DataFrame({
        "segment_id": np.repeat(seg_gdf["segment_id"].to_numpy(), [len(ids) for ids in seg_edge_ids]),
        "edge_id": np.concatenate(seg_edge_ids),
    })
    print(f"  [3/6] Computing paired Built-Today closure detours for {len(seg_gdf):,} city street segments...")
    alt_route_m, alt_extra_m, is_cutoff, ride_direct, ride_extra_m, ride_cutoff = _compute_paired_closure_detours(
        all_edges,
        nodes_gdf,
        seg_edge_ids,
        seg_corridor,
        seg_corridor_key,
        corridor_edge_ids,
        seg_end_clusters,
        seg_direct_m,
        node_xy_map,
    )
    alt_extra_m = np.minimum(alt_extra_m, ride_extra_m)
    seg_gdf["ride_closed_m"] = np.round(ride_direct, 0).astype(int)
    seg_gdf["ride_extra_m"] = np.round(ride_extra_m, 0).astype(int)
    seg_gdf["ride_cutoff"] = ride_cutoff
    t_ride = np.clip((ride_extra_m - DETOUR_GRACE_M) / DETOUR_SPAN_M, 0.0, 1.0)
    seg_gdf["score_no_alternative_ride"] = np.where(ride_cutoff, 100.0, (t_ride ** 1.8) * 100.0).round(1)
    direct_arr = np.asarray(seg_direct_m, dtype=np.float64)
    seg_gdf["alt_route_m"] = np.round(direct_arr + alt_extra_m, 0).astype(int)
    seg_gdf["alt_extra_m"] = np.round(alt_extra_m, 0).astype(int)
    seg_gdf["alt_detour_ratio"] = np.round(
        np.clip((direct_arr + alt_extra_m) / np.maximum(direct_arr, 180.0), 1.0, 8.0), 2
    )
    seg_gdf["alt_cutoff"] = is_cutoff

    # Human-readable parallel-alternative label (absolute extra distance, so short segments are not penalised by ratios)
    seg_gdf["parallel_alt_class"] = np.select(
        [
            is_cutoff | (alt_extra_m >= DETOUR_CAP_M - 2.0),
            alt_extra_m >= 1100,
            alt_extra_m >= DETOUR_GRACE_M,
        ],
        [
            "No Low-Stress Bypass (Cut Off / 1.3+ mi)",
            "Large Bypass Detour (0.7-1.3 mi)",
            "Moderate Bypass Detour (0.25-0.7 mi)",
        ],
        default="Easy Parallel Alternative (<=0.25 mi)",
    )

    # --- 4/6 Six Transparent Normalized Sub-Scores (0-100) ---
    print("  [4/6] Scoring 6 transparent pillars & precomputing Original vs. Bike-First No-Alternative lenses...")

    # Pillar 1: No Parallel Low-Stress Alternative
    # 0 pts for detours <= 0.25 mi (402 m), convex (^1.8) ramp so moderate detours stay low and only
    # large detours (about 1.0-1.28+ mi, or no calm way around at all) score heavily.
    t_alt = np.clip((alt_extra_m - DETOUR_GRACE_M) / DETOUR_SPAN_M, 0.0, 1.0)
    seg_gdf["score_no_alternative"] = np.where(is_cutoff, 100.0, (t_alt ** 1.8) * 100.0).round(1)

    # Pillar 2: Connectivity & Island Bridging Today
    p_isl = _pct_rank_pos(seg_gdf["islands_bridged_today"])
    p_unl = _pct_rank_pos(seg_gdf["unlocked_pop_jobs_today"])
    p_bar = _pct_rank_pos(seg_gdf["barrier_pairs_relieved"])
    seg_gdf["score_connectivity"] = (0.35 * p_isl + 0.45 * p_unl + 0.20 * p_bar).round(1)

    # Pillar 3: Blocked Short-Trip & Everyday Latent Demand
    p_blk = _pct_rank_pos(seg_gdf["blocked_commute_3mi"])
    p_evd = _pct_rank_pos(seg_gdf["everyday_3mi"])
    p_lat = _pct_rank_pos(seg_gdf["latent_demand_score"])
    seg_gdf["score_demand"] = (0.45 * p_blk + 0.30 * p_evd + 0.25 * p_lat).round(1)

    # Pillar 4: Bike/Ped-Only Safety (ZERO car-on-car crash inflation!)
    p_pb = _pct_rank_pos(seg_gdf["ped_bike_ksi_per_mile"])
    p_hin_bp = seg_gdf["any_hin_bikeped"].astype(float) * 100.0
    seg_gdf["score_safety_bikeped"] = (0.65 * p_pb + 0.35 * p_hin_bp).round(1)

    # Pillar 5: All Vision Zero Crashes + High Speed (preserved for original & stroad-urgency lenses)
    p_ksi = _pct_rank_pos(seg_gdf["ksi_per_mile"])
    p_hin = seg_gdf["any_hin"].astype(float) * 100.0
    p_spd = ((seg_gdf["posted_mph"].clip(25, 55) - 25.0) / 30.0) * 100.0
    seg_gdf["score_safety_all"] = (0.35 * p_ksi + 0.30 * p_pb + 0.20 * p_hin + 0.15 * p_spd).round(1)
    seg_gdf["score_safety"] = seg_gdf["score_safety_all"]  # backward compatibility

    # Pillar 6: Zero-Car Equity
    seg_gdf["score_equity"] = _pct_rank_pos(seg_gdf["zero_veh_share"]).round(1)

    # --- 5/6 Attach 1.5-Mile Area Cycling Propensity ---
    print("  [5/6] Attaching 1.5-mile Area Cycling Propensity surface...")
    pts = gpd.GeoDataFrame(geometry=seg_gdf.geometry.centroid, crs=cfg.metric_crs)
    j = gpd.sjoin_nearest(
        pts,
        bg_prop[["area_cycling_propensity", "propensity_multiplier", "propensity_tier", "geometry"]],
        how="left",
        max_distance=1500.0,
    )
    j = j[~j.index.duplicated(keep="first")]
    seg_gdf["area_cycling_propensity"] = j["area_cycling_propensity"].fillna(50.0).round(1).to_numpy()
    seg_gdf["propensity_multiplier"] = j["propensity_multiplier"].fillna(0.85).round(3).to_numpy()
    seg_gdf["propensity_tier"] = j["propensity_tier"].fillna("Moderate Propensity").to_numpy()

    # Lens A: Original Balanced (PRESERVED!)
    seg_gdf["main_segment_score"] = (
        0.30 * seg_gdf["score_connectivity"]
        + 0.35 * seg_gdf["score_demand"]
        + 0.25 * seg_gdf["score_safety_all"]
        + 0.10 * seg_gdf["score_equity"]
    ).round(1)
    seg_gdf["propensity_segment_score"] = (
        (seg_gdf["main_segment_score"] * seg_gdf["propensity_multiplier"]) / 1.35
    ).clip(0.0, 100.0).round(1)
    seg_gdf["main_rank"] = seg_gdf["main_segment_score"].rank(ascending=False, method="min").astype(int)
    seg_gdf["propensity_rank"] = seg_gdf["propensity_segment_score"].rank(ascending=False, method="min").astype(int)
    seg_gdf["rank_shift"] = seg_gdf["main_rank"] - seg_gdf["propensity_rank"]

    # Lens B: No-Alternative Gaps (Bike-First — rewards irreplaceable chokepoints, drops car-on-car crash bias!)
    seg_gdf["bike_first_main_score"] = (
        BIKE_FIRST_WEIGHTS["no_alternative"] * seg_gdf["score_no_alternative"]
        + BIKE_FIRST_WEIGHTS["no_alternative_ride"] * seg_gdf["score_no_alternative_ride"]
        + BIKE_FIRST_WEIGHTS["connectivity"] * seg_gdf["score_connectivity"]
        + BIKE_FIRST_WEIGHTS["demand"] * seg_gdf["score_demand"]
        + BIKE_FIRST_WEIGHTS["safety_bikeped"] * seg_gdf["score_safety_bikeped"]
        + BIKE_FIRST_WEIGHTS["equity"] * seg_gdf["score_equity"]
    ).round(1)
    seg_gdf["bike_first_prop_score"] = (
        (seg_gdf["bike_first_main_score"] * seg_gdf["propensity_multiplier"]) / 1.35
    ).clip(0.0, 100.0).round(1)
    seg_gdf["bike_first_main_rank"] = seg_gdf["bike_first_main_score"].rank(ascending=False, method="min").astype(int)
    seg_gdf["bike_first_prop_rank"] = seg_gdf["bike_first_prop_score"].rank(ascending=False, method="min").astype(int)

    # Rows (and the top-300 public layer) follow the site's default ranking: bike-first, area-weighted
    seg_gdf = seg_gdf.sort_values(
        ["bike_first_prop_score", "bike_first_main_score", "segment_id"], ascending=[False, False, True]
    ).reset_index(drop=True)

    # --- 6/6 Save Parquet, CSV, and Public GeoJSON ---
    pq_out = out_dir / "austin_street_segments_scored.parquet"
    csv_out = out_dir / "austin_street_segments_scored.csv"
    gj_out = pub_dir / "austin_street_segments_top300.geojson"

    seg_gdf.to_parquet(pq_out, index=False)
    seg_edge_map.to_parquet(out_dir / "segment_edge_map.parquet", index=False)
    seg_gdf.drop(columns=["geometry"]).to_csv(csv_out, index=False)

    top_gj = seg_gdf.head(300).to_crs("EPSG:4326").copy()
    top_gj["geometry"] = top_gj.geometry.simplify(0.00012, preserve_topology=False)
    top_gj.to_file(gj_out, driver="GeoJSON")

    # Summary Diagnostics
    print("\n=== PARALLEL LOW-STRESS ALTERNATIVE DISTRIBUTION (ALL CITY STREET SEGMENTS, NO FRONTAGE ROADS) ===")
    print(seg_gdf["parallel_alt_class"].value_counts().to_string())

    cols_cmp = [
        "bike_first_prop_rank", "propensity_rank", "segment_label", "council_district",
        "corridor_miles", "plan_status", "alt_extra_m", "ride_extra_m",
        "score_no_alternative", "score_no_alternative_ride", "bike_first_prop_score", "propensity_segment_score",
    ]
    print("\n=== TOP 20 SEGMENTS UNDER NEW 'NO-ALTERNATIVE GAPS (BIKE-FIRST)' LENS (AREA DEMAND VARIANT) ===")
    print(seg_gdf.sort_values("bike_first_prop_rank")[cols_cmp].head(20).round(1).to_string(index=False))

    print("\n=== NORTH LAMAR SPOT-CHECK: 38TH-45TH VS. NORTH OF 51ST (EMPIRICAL PARALLEL-BYPASS TEST!) ===")
    nl = seg_gdf[seg_gdf["street_name"].str.contains("N Lamar", case=False, na=False)].sort_values("bike_first_prop_rank")
    print(nl[cols_cmp].head(15).round(1).to_string(index=False))

    return {"parquet": pq_out, "csv": csv_out, "geojson": gj_out}
